"""Optional scan texture, synthesized after the film and color adjustments.

This is an output-stage model of visible granularity. It uses no source
photographs. The stock's stochastic emulsion is an independent earlier stage.
"""
from functools import lru_cache
from math import sqrt

import numpy as np
from scipy.ndimage import gaussian_filter

from corrections import SRGB_LUMA
from portra import latent_field


@lru_cache(maxsize=128)
def _kernel(sigma):
    """The sampled one-dimensional Gaussian used by the two-axis filter."""
    radius = int(3.5 * sigma + .5)
    x = np.arange(-radius, radius + 1, dtype=float)
    kernel = np.exp(-.5 * (x / sigma)**2)
    return kernel / kernel.sum()


@lru_cache(maxsize=128)
def _preview_gain(sigma, reduction):
    """Approximate the RMS after downsampling a full export for Fit or Fast.

    A square box applied to separable noise has RMS equal to the one-axis
    variance ratio. Interpolate between adjacent integral box widths.
    The detail view uses the exact delivered pixels.
    """
    if reduction <= 1.:
        return 1.
    kernel = _kernel(sigma)
    corr = np.correlate(kernel, kernel, 'full')[len(kernel)-1:]
    corr /= corr[0]

    def box(width):
        lag = np.arange(1, min(width, len(corr)))
        return (width + 2 * ((width - lag) @ corr[lag])) / width**2

    n = int(reduction)
    return box(n) + (box(n + 1) - box(n)) * (reduction - n)


def _field(plane, sigma, pad):
    """Smooth across tile and band boundaries while preserving unit RMS."""
    kernel = _kernel(sigma)
    filtered = gaussian_filter(plane, sigma, truncate=3.5)
    result = filtered[pad:-pad, pad:-pad]
    result *= np.float32(1. / (kernel @ kernel))
    return result


def apply_scan_grain(rgb, xy, seed, settings, export_edge, reduction=1., mono=False):
    """Perturb a writable display-linear RGB band, keeping crop origin absolute."""
    # A fine core remains visible on small exports. Let the radius grow
    # slowly for larger prints, where the native grain is already stronger.
    scale = min(1.55, max(1., (export_edge / 1024.) ** .19))
    radius = .49 * (settings.scan_size / 100.) ** .85 * scale
    gain = _preview_gain(radius, reduction)
    sigma = sqrt((radius / reduction)**2 + (1. - reduction**-2) / 12.)
    rough = settings.scan_roughness / 100.
    color = 0. if mono else settings.scan_color / 100.
    cluster = max(1., 2.6 * sigma)
    dye = max(.65, 1.22 * sigma)
    pad = int(3.5 * max(cluster, dye) + .5)
    h, w = rgb.shape[:2]
    # Use a separate random stream from the film response. The one-tile
    # shift gives the filter a well-defined halo at the upper and left edges.
    key = int(seed) ^ ((0x67A9C275 + 0x9E3779B1 * int(settings.scan_seed)) & 0xffffffff)
    origin = (xy[0] + 256 - pad, xy[1] + 256 - pad)
    field = latent_field((h + 2*pad, w + 2*pad), origin, key, normal=True)
    shared = _field(field[0], sigma, pad)
    if rough:
        # Slowly varying grain energy creates irregular clumps. Vary
        # texture without changing mean luminance or overall RMS.
        variation = .53 * rough
        energy = _field(field[1], cluster, pad)
        energy *= variation
        energy += 1.
        shared *= np.maximum(energy, 0.) / sqrt(1. + variation**2)
        del energy
    if color:
        red = _field(field[2], dye, pad)
        blue = _field(field[3], dye, pad)
        red *= color * .85
        blue *= color * .85
        # Two opponent axes have zero weighted luma to first order.
        green = -(SRGB_LUMA[0] * red + SRGB_LUMA[2] * blue) / SRGB_LUMA[1]
        offsets = (red, green, blue)
    else:
        offsets = (0., 0., 0.)
    del field

    # The reference varies mainly in brightness across all three channels.
    # Work in a perceptual scale so a blue sky gets comparable fluctuation
    # in its weak red channel. Return to linear light for the output profile.
    light = np.sqrt(np.clip(rgb @ SRGB_LUMA, 0., 1.))
    scale = (7.45 / 255.) * gain * (settings.scan_amount / 100.)
    envelope = scale * np.sqrt(np.maximum(0., 4. * light * (1. - light)))
    for c, offset in enumerate(offsets):
        channel = rgb[..., c]
        clipped = np.clip(channel, 0., 1.)
        tone = np.where(clipped <= .0031308, 12.92 * clipped,
                        1.055 * clipped**(1. / 2.4) - .055)
        delta = (shared + offset) * envelope
        # Symmetric headroom avoids lifting black, tinting white or clipping
        # colors outside display RGB that a wide-gamut TIFF can still hold.
        room = np.maximum(0., np.minimum(tone, 1. - tone))
        tone += np.clip(delta, -room, room)
        linear = np.where(tone <= .04045, tone / 12.92, ((tone + .055) / 1.055)**2.4)
        channel += np.where((channel > 0.) & (channel < 1.), linear - clipped, 0.)
