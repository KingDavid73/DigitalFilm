"""In-memory reference previews and compact, display-referred scene measurements."""
import io
import struct
import threading

import numpy as np
from PIL import ExifTags, Image, ImageCms, ImageOps
import rawpy

from browse_preview import _adobe_to_srgb, _camera_image
from imaging import SRGB
from raw_formats import RAW_FORMATS


MAX_REFERENCE_BYTES = 512 * 1024**2
_FORMATS = {'.jpeg': 'JPEG', '.jpg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP',
            '.tif': 'TIFF', '.tiff': 'TIFF', **dict.fromkeys(RAW_FORMATS, 'RAW')}
_EDGE = 960
_DECODE = threading.Lock()
_BAD_IMAGE = (OSError, ValueError, SyntaxError, TypeError, KeyError, IndexError,
              struct.error, Image.DecompressionBombError, ImageCms.PyCMSError,
              rawpy.LibRawError, OverflowError)


def _bounded(size, maximum=100_000_000):
    width, height = size
    if min(width, height) < 1 or width * height > maximum:
        raise ValueError('Unsupported image dimensions.')


def _normalized(photo):
    """Transpose the image and convert any embedded profile before stripping it."""
    _bounded(photo.size)
    if photo.format in ('PNG', 'WEBP') and getattr(photo, 'is_animated', False):
        raise ValueError('Use a still image.')
    icc = photo.info.get('icc_profile')
    adobe = False
    if photo.format == 'JPEG' and not icc:
        exif = photo.getexif()
        adobe = (ExifTags.IFD.Interop in exif.get_ifd(ExifTags.IFD.Exif)
                 and exif.get_ifd(ExifTags.IFD.Interop).get(1) == 'R03')
    # Work at preview size, including native reduced-size JPEG decoding.
    photo.thumbnail((_EDGE, _EDGE), Image.Resampling.LANCZOS)
    ImageOps.exif_transpose(photo, in_place=True)
    alpha = None
    if 'A' in photo.getbands() or 'transparency' in photo.info:
        alpha = photo.convert('RGBA').getchannel('A')
    if photo.mode in ('I;16', 'I;16L', 'I;16B', 'I;16N'):
        photo = Image.fromarray((np.asarray(photo) >> 8).astype('uint8'))
    if photo.mode not in ('L', 'CMYK') or not icc:
        photo = photo.convert('RGB')
    if icc:
        source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        photo = ImageCms.profileToProfile(photo, source, SRGB, outputMode='RGB')
    elif adobe:
        photo = _adobe_to_srgb(photo)
    if alpha is not None:
        photo = Image.composite(photo, Image.new('RGB', photo.size, '#808080'), alpha)
    # Never return the input JPEG verbatim. A fresh pixel-only image drops
    # comments, private ICC tags, EXIF (including location), XMP and thumbnails.
    output = io.BytesIO()
    Image.fromarray(np.asarray(photo)).save(output, 'JPEG', quality=92, subsampling=0)
    return output.getvalue()


def _raf_preview(data):
    if len(data) < 92 or not data.startswith(b'FUJIFILMCCD-RAW'):
        raise ValueError('Invalid RAF header.')
    start, count = struct.unpack_from('>II', data, 84)
    if start >= 92 and 4 <= count <= 32 * 1024**2 and start + count <= len(data):
        try:
            with Image.open(io.BytesIO(data[start:start+count]), formats=['JPEG']) as photo:
                return _normalized(photo)
        except _BAD_IMAGE:
            pass
    return _raw_preview(data, embedded=False)


def _raw_preview(data, *, embedded=True):
    # References stay in memory, with a fresh pixel-only JPEG for every path.
    with rawpy.imread(io.BytesIO(data)) as raw:
        if embedded:
            try:
                with _camera_image(raw) as preview:
                    return _normalized(preview)
            except _BAD_IMAGE:
                pass
        _bounded((raw.sizes.width, raw.sizes.height))
        rgb = raw.postprocess(half_size=True, use_camera_wb=True, output_color=rawpy.ColorSpace.sRGB)
        return _normalized(Image.fromarray(rgb))


def reference_preview(content: bytes, suffix: str) -> bytes:
    """Decode one browser upload. The result is an untagged sRGB display JPEG."""
    if not isinstance(content, bytes) or not 0 < len(content) <= MAX_REFERENCE_BYTES:
        raise ValueError('Choose a reference up to 512 MiB.')
    kind = _FORMATS.get(suffix.lower()) if isinstance(suffix, str) else None
    if not kind:
        raise ValueError('Choose a JPEG, PNG, WebP, TIFF or supported RAW reference.')
    # Keep the peak cost of many concurrently selected references bounded.
    try:
        with _DECODE:
            if kind == 'RAW':
                return _raf_preview(content) if suffix.lower() == '.raf' else _raw_preview(content)
            with Image.open(io.BytesIO(content), formats=[kind]) as photo:
                if photo.format != kind:
                    raise ValueError('Mismatched reference format.')
                return _normalized(photo)
    except _BAD_IMAGE:
        raise ValueError('Cannot read that reference. Try a still sRGB JPEG up to 100 MP.') from None


def describe_preview(jpeg: bytes) -> dict:
    """Measure an sRGB preview, not linear scene exposure or output clipping.

    Luma is weighted encoded RGB. The three color bins split at 64 and 192.
    Rows of the grids run top to bottom and columns run left to right.
    """
    if not isinstance(jpeg, bytes) or not 0 < len(jpeg) <= 32 * 1024**2:
        raise ValueError('Expected a JPEG preview.')
    try:
        with Image.open(io.BytesIO(jpeg), formats=['JPEG']) as image:
            size = image.size
            _bounded(size, 8_000_000)
            image.thumbnail((512, 512), Image.Resampling.BOX)
            rgb = np.asarray(image.convert('RGB'))
    except _BAD_IMAGE:
        raise ValueError('Cannot measure that JPEG preview.') from None
    luma = rgb @ np.array([.2126, .7152, .0722], dtype='f')
    chroma = rgb.max(axis=2) - rgb.min(axis=2)
    dark, bright = luma < 64, luma >= 192
    bands = (dark, ~(dark | bright), bright)

    def mean_color(pixels):
        return np.rint(pixels.mean(axis=(0, 1) if pixels.ndim == 3 else 0)).astype(int).tolist()

    def grid(values, measure):
        return [[measure(tile) if tile.size else None for tile in np.array_split(row, 3, axis=1)]
                for row in np.array_split(values, 3, axis=0)]

    return {
        'size': list(size),
        'luma_p05_p50_p95': np.rint(np.percentile(luma, [5, 50, 95])).astype(int).tolist(),
        'chroma_p50_p90': np.rint(np.percentile(chroma, [50, 90])).astype(int).tolist(),
        'dark_frac_lt64': round(float(dark.mean()), 4),
        'bright_frac_ge192': round(float(bright.mean()), 4),
        'dark_mid_bright_rgb': [mean_color(rgb[mask]) if mask.any() else None for mask in bands],
        'luma_grid_3x3': grid(luma, lambda tile: round(float(np.median(tile)))),
        'rgb_grid_3x3': grid(rgb, mean_color),
    }
