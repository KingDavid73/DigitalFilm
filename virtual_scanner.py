"""Optional lab interpretations of a stock's linear RGB scan.

These creative approximations act before strength blending and user grading.
The profiles describe lab looks and use no proprietary device calibration.
All spatial supports are local so a crop can match the corresponding full scan.
"""
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter

from corrections import SRGB_LUMA


SCANNERS = {
    'original': 'Original', 'frontier': 'Frontier', 'noritsu': 'Noritsu',
    'drum': 'Drum', 'minilab': 'Minilab', 'neutral': 'Neutral',
}


def scanner_settings(data):
    name = data.get('scanner', 'original')
    amount = data.get('scanner_amount', 100)
    if not isinstance(name, str) or name not in SCANNERS:
        raise ValueError('Choose an available scanner.')
    if type(amount) not in (int, float) or not 0 <= amount <= 100 or amount != int(amount):
        raise ValueError('Scanner amount must be a whole number from 0 to 100.')
    return dict(scanner=name, scanner_amount=int(amount))


@dataclass(frozen=True)
class _Lab:
    # Gaussian sampling aperture and acutance radius, in microns on the film.
    aperture: float
    radius: float
    veil: float
    sharpen: float
    # Neutral patch readings in linear light and a two-axis separation matrix
    # on R-G and B-G. The matrix cannot introduce a cast into a neutral patch.
    levels: tuple
    separation: tuple


_INPUT = (0., .005, .02, .06, .18, .40, .70, 1.)
_LABS = {
    # Richer shadow cut and stronger separation in magenta and red.
    'frontier': _Lab(3.7, 9., .006, .42,
                     (.0002, .0031, .014, .049, .182, .438, .753, .994),
                     (1.086, .028, .012, 1.045)),
    # Less veil, open low tones, gentler highlight contrast.
    'noritsu': _Lab(2.8, 8., .003, .29,
                    (.0008, .007, .0255, .072, .197, .407, .683, .971),
                    (.977, -.012, -.018, .987)),
    # Small spot and slight acutance recovery, close to the native palette.
    'drum': _Lab(1.35, 6., .001, .21,
                 (.0001, .0045, .0185, .058, .18, .408, .714, .997),
                 (1.012, 0., 0., 1.012)),
    # Larger aperture, stronger light scatter and aggressive edge correction.
    'minilab': _Lab(5.6, 14., .019, .84,
                    (.0006, .003, .013, .047, .218, .504, .821, .998),
                    (1.16, -.026, -.043, 1.125)),
    # Preserve grain and reserve extra room at both ends for further edits.
    'neutral': _Lab(0., 0., 0., 0.,
                    (.002, .009, .031, .078, .184, .358, .581, .859),
                    (.925, 0., 0., .925)),
}


def _radius(sigma):
    return int(3.5 * sigma + .5)


def scanner_padding(settings, pitch):
    """Support of the sampling aperture followed by the contrast mask."""
    if settings.scanner == 'original' or not settings.scanner_amount:
        return 0
    lab = _LABS[settings.scanner]
    return _radius(lab.aperture / pitch) + _radius(lab.radius / pitch)


@lru_cache(maxsize=len(_LABS))
def _response(lab):
    # A smooth monotone lookup with a linear continuation above display white.
    curve = PchipInterpolator(_INPUT, lab.levels)
    values = curve(np.linspace(0., 1., 16385)).astype('f')
    return values, float(curve.derivative()(1.))


def _map(y, lab):
    table, slope = _response(lab)
    pos = np.clip(y, 0., 1.) * (len(table) - 1)
    i = np.minimum(pos.astype('i'), len(table) - 2)
    mapped = table[i] + (table[i + 1] - table[i]) * (pos - i.astype('f'))
    mapped += np.minimum(y, 0.)
    mapped += slope * np.maximum(y - 1., 0.)
    return mapped


def apply_scanner(scan, settings, pitch, mono=False):
    """Return extended linear sRGB. Pitch is film microns per sample."""
    if settings.scanner == 'original' or not settings.scanner_amount:
        return scan
    lab = _LABS[settings.scanner]
    aperture = lab.aperture / pitch
    if _radius(aperture):
        sampled = gaussian_filter(scan, (aperture, aperture, 0.), truncate=3.5)
    else:
        sampled = scan
    r, g, b = np.moveaxis(sampled, -1, 0)
    rg, bg = r - g, b - g
    gray = g + SRGB_LUMA[0] * rg + SRGB_LUMA[2] * bg
    signal = gray
    radius = lab.radius / pitch
    if _radius(radius):
        # Stray light broadens transitions. Edge correction preferentially
        # restores small textures, fading at abrupt steps and near black/white.
        edge = gray - gaussian_filter(gray, radius, truncate=3.5)
        width = .0001 + .26 * np.maximum(gray * (1. - gray), 0.)
        signal = gray - lab.veil * edge + lab.sharpen * edge / (1. + (edge / width)**2)
    target = _map(signal, lab)
    if mono:
        result = np.broadcast_to(target[..., None], scan.shape).copy()
    else:
        # Match dye separation to the tone response without dividing by
        # near-black luminance or magnifying strongly saturated light sources.
        a, c, d, e = lab.separation
        gain = 1. + (target - gray - lab.levels[0]) / (.015 + np.maximum(gray, 0.))
        gain = np.clip(gain, .55, 1.4)
        weight = 1. / (1. + 3. * (rg * rg + bg * bg))
        red = (rg + weight * ((a - 1.) * rg + c * bg)) * gain
        blue = (bg + weight * (d * rg + (e - 1.) * bg)) * gain
        green = target - SRGB_LUMA[0] * red - SRGB_LUMA[2] * blue
        result = np.stack((green + red, green, green + blue), axis=-1)
    if settings.scanner_amount != 100:
        result = scan + (settings.scanner_amount / 100.) * (result - scan)
    return result
