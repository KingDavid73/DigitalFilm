"""Estimate one global color transform from a RAW file's embedded camera rendering."""
from dataclasses import dataclass
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps
from scipy.ndimage import gaussian_filter1d, map_coordinates


def _paired_images(path, clean):
    # The preview helper also handles Fuji's Adobe RGB JPEGs without an ICC.
    from browse_preview import _BAD_PREVIEW, _embedded
    from imaging import SRGB

    try:
        data = _embedded(path, False)
        with Image.open(io.BytesIO(data), formats=['JPEG']) as camera:
            edge = max(clean.shape[:2])
            camera.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            ImageOps.exif_transpose(camera, in_place=True)
            icc = camera.info.get('icc_profile')
            target = camera.convert('RGB')
            if icc:
                source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
                target = ImageCms.profileToProfile(target, source, SRGB, outputMode='RGB')
    except _BAD_PREVIEW as exc:
        raise ValueError('Camera look needs an embedded JPEG or bitmap preview. Choose Clean RAW instead.') from exc
    # Camera aspect-ratio settings may crop the sensor. Pair the central
    # region only for fitting, leaving all original pixels in the final image.
    raw = ImageOps.fit(Image.fromarray(clean), target.size, method=Image.Resampling.LANCZOS)
    return np.asarray(raw).reshape(-1, 3), np.asarray(target).reshape(-1, 3)


def _tone(x, y):
    # Match per-channel quantiles to avoid learning edges from a lens-corrected
    # JPEG. Count tied (especially clipped) values once at their middle rank.
    def ranks(values):
        counts = np.bincount(values, minlength=256)
        levels = np.flatnonzero(counts)
        mid = (counts.cumsum() - counts * .5) / len(values)
        return levels, mid[levels]

    levels, px = ranks(x)
    targets, py = ranks(y)
    mapped = np.interp(px, py, targets)
    # Anchor missing ends of a narrow exposure range. Smooth the offset,
    # keeping a small positive slope even where the camera JPEG clipped.
    if levels[0] > 16:
        levels, mapped = np.r_[0, levels], np.r_[0, mapped]
    if levels[-1] < 239:
        levels, mapped = np.r_[levels, 255], np.r_[mapped, 255]
    bins = np.arange(256)
    shift = gaussian_filter1d(np.interp(bins, levels, mapped - levels), 5., mode='nearest')
    return np.maximum.accumulate(.92 * bins + shift) + .08 * bins


def _mix(x, y):
    # Fit the remaining errors to red-green and blue-green differences.
    # This preserves the fitted gray axis. Robust reweighting suppresses
    # unmatched details and a ridge term stabilizes limited color ranges.
    x, y = x[::4], y[::4]
    chroma = x[:, [0, 2]] - x[:, 1:2]
    delta = y - x
    model = np.zeros((2, 3))
    for _ in range(4):
        error = delta - chroma @ model
        weight = 1. / (1. + np.mean(error**2, axis=1) / 100.)
        weighted = chroma.T * weight
        model = np.linalg.solve(weighted @ chroma + 10 * len(x) * np.eye(2), weighted @ delta)
    matrix = np.eye(3) + np.array([[1, 0], [-1, -1], [0, 1]]) @ model
    if np.mean(np.ptp(y, axis=1)) < 1.:
        matrix[:] = matrix.mean(axis=1, keepdims=True)
    return matrix.astype('f')


@dataclass(frozen=True)
class CameraLook:
    curves: np.ndarray
    matrix: np.ndarray

    def apply(self, rgb):
        """Apply to a band of linear sRGB without using image coordinates."""
        out = np.empty_like(rgb, dtype='f', order='C')
        for c, curve in enumerate(self.curves):
            map_coordinates(curve, [rgb[..., c] * 4096.], output=out[..., c],
                            order=1, mode='nearest', prefilter=False)
        out = out @ self.matrix
        # Smooth shoulder through and beyond the JPEG white point.
        excess = np.maximum(out - .97, 0.)
        out -= excess * excess / (.03 + excess)
        np.maximum(out, 0., out=out)
        return np.where(out <= .04045, out / 12.92, ((out + .055) / 1.055)**2.4)


def fit_camera(path: Path, clean_rgb: np.ndarray) -> CameraLook:
    """Fit from the unedited, oriented, 8-bit sRGB preview of the full sensor."""
    x, y = _paired_images(path, clean_rgb)
    tone = np.stack([_tone(a, b) for a, b in zip(x.T, y.T)])
    matrix = _mix(tone[np.arange(3), x], y)
    # Bake the transfer to sRGB into 1D tables. Above diffuse white, retain
    # two stops of RAW headroom with a gradual approach to display white.
    linear = np.linspace(0., 4., 16385)
    encoded = np.where(linear <= .0031308, 12.92 * linear, 1.055 * linear ** (1/2.4) - .055)
    curves = np.stack([np.interp(encoded * 255., np.arange(256), t / 255.) for t in tone])
    headroom = np.maximum(linear - 1., 0.)
    curves += (1.04 - curves) * headroom / (.55 + headroom)
    return CameraLook(curves.astype('f'), matrix)
