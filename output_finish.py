"""Destination sharpening after sizing, immediately before encoding the file."""
import math

import numpy as np
from scipy.ndimage import gaussian_filter, sobel


_BAND = 160


def _recipe(intent, long_inches, distance_inches, long_pixels):
    # Screen presets describe the final raster, not device calibration.
    # Phone is a modest boost for high-density, small presentations.
    if intent == 'phone':
        return .76, .76
    if intent == 'monitor':
        return .64, .60
    if intent not in ('glossy', 'matte'):
        raise ValueError('Unknown output intent.')
    if not (4 <= long_inches <= 100 and 6 <= distance_inches <= 200 and long_pixels > 0):
        raise ValueError('Invalid print size or viewing distance.')
    # Heuristic, not a measured paper profile. Project 0.4 arc
    # minute at the chosen viewing distance onto the printed pixel grid.
    # A matte surface gets a slightly broader, stronger enhancement.
    ppi = long_pixels / long_inches
    # At 300 ppi viewed from 36 inches this gives roughly 1.26 pixels.
    radius = math.radians(.4/60) * distance_inches * ppi
    matte = intent == 'matte'
    sigma = min(3.2, max(.62, radius) * (1.18 if matte else 1.))
    return sigma, (.84 if matte else .69)


def finish(pixels, intent, amount, long_inches, distance_inches, long_pixels):
    """Apply in place to a fresh 8-bit sRGB or 16-bit ROMM output array.

    The same encoded-luma correction is added to all three channels, limited
    by the available headroom so chroma differences and hard clipping survive.
    Keep the original upper halo before overwriting each strip.
    """
    if intent == 'master' or amount == 0:
        return pixels
    if amount not in (1, 2, 3):
        raise ValueError('Choose low, standard or high output sharpening.')
    sigma, gain = _recipe(intent, long_inches, distance_inches, long_pixels)
    gain *= (.55, 1., 1.45)[amount - 1]
    if pixels.dtype == np.uint8:
        weights = np.array([.2126, .7152, .0722], dtype='f')
    elif pixels.dtype == np.uint16:
        weights = np.array([.28804, .71187, .00009], dtype='f')
    else:
        raise ValueError('Output sharpening needs an encoded RGB photo.')
    scale = np.iinfo(pixels.dtype).max
    pad = math.ceil(3*sigma)
    previous = None
    for start in range(0, len(pixels), _BAND):
        end = min(start+_BAND, len(pixels))
        block = pixels[start:end+pad].astype('f')
        light = (block @ weights) * (255./scale)
        if previous is not None:
            light = np.concatenate((previous, light))
        first = 0 if previous is None else pad
        core = slice(first, first + end-start)
        previous = light[core][-pad:].copy()
        rgb = block[:end-start]
        detail = light[core] - gaussian_filter(light, sigma, radius=pad)[core]
        # Soft threshold for sub-code-value changes. Taper very strong
        # edges to limit bright and dark halos to about nine levels at High.
        magnitude = np.abs(detail)
        delta = np.sign(detail) * np.maximum(magnitude-.85, 0.) / (1.+(magnitude/15.)**2)
        # A coherent transition has directional support across neighboring
        # rows or columns. Give isolated grain and fine checkerboard aliasing
        # much less gain, especially on phone-sized presentations.
        edge = sobel(light, axis=1)[core]**2 + sobel(light, axis=0)[core]**2
        gate = 4.5 if intent == 'phone' else 3.5
        delta *= (gain * (scale/255.)) * edge / (edge + (8*gate)**2)
        np.clip(delta, -rgb.min(axis=2), scale-rgb.max(axis=2), out=delta)
        pixels[start:end] = rgb + np.rint(delta)[..., None]
    return pixels
