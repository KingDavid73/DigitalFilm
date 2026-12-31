"""Light spread on the film plane, operating on linear exposure records."""
from math import sqrt

import numpy as np
from scipy.ndimage import gaussian_filter, uniform_filter


# Nominal Gaussian sigmas in microns on the virtual film. These are creative
# controls. The Stock setting retains the original per-stock reflection model.
BLOOM_UM = 96.
DIFFUSION_UM = 28.


def _boxes(sigma):
    """Three centered boxes for large blurs. Use a Gaussian for small kernels."""
    if sigma < 3.:
        return ()
    # A width-w box has variance (w*w-1)/12. Choose adjacent odd widths
    # whose combined variance best matches sigma**2, with no resampling
    # grid to line up between a full image, a band and a detail preview.
    narrow = int(sqrt(4 * sigma**2 + 1))
    if narrow % 2 == 0:
        narrow -= 1
    count = round((12 * sigma**2 - 3 * (narrow**2 - 1)) / (4 * (narrow + 1)))
    return (narrow,) * (3 - count) + (narrow + 2,) * count


def _spread(field, sigma):
    boxes = _boxes(sigma)
    if not boxes:
        return gaussian_filter(field, sigma, truncate=3.5)
    out = uniform_filter(field, boxes[0])
    for width in boxes[1:]:
        uniform_filter(out, width, output=out)
    return out


def _support(sigma):
    boxes = _boxes(sigma)
    return sum(width // 2 for width in boxes) if boxes else int(3.5 * sigma + .5)


def extra_padding(settings, stock, film_pitch):
    """Additional support beyond the stock halo already budgeted by Frame.photo."""
    if not settings.strength:
        return 0
    # Custom reflection, bloom and diffusion all read the same unmodified
    # source, so the widest support covers all three. Development follows.
    support = 0
    if settings.halation == 'custom' and settings.halo_amount:
        support = _support(settings.halo_radius / film_pitch)
    if settings.bloom:
        support = max(support, _support(BLOOM_UM / film_pitch))
    if settings.diffusion:
        support = max(support, _support(DIFFUSION_UM / film_pitch))
    return max(0, support - int(3.5 * stock.halo / film_pitch))


def _highlights(peak, threshold):
    # Ease into the threshold from above, preserving flat walls and skies.
    excess = np.maximum(peak - threshold, 0.)
    excess *= excess / (excess + .15 * threshold)
    return excess


def apply_optics(records, pitch, stock, boost, settings):
    """Modify the reconstructed records in place, before density and grain."""
    mode = settings.halation if settings else 'stock'
    builtin = mode == 'stock' and stock.halo
    custom = mode == 'custom' and settings.halo_amount
    bloom = settings and settings.bloom
    diffusion = settings and settings.diffusion
    if builtin or custom or bloom:
        # Capture the source once so diffusion cannot weaken a point light
        # and the bloom never generates a second halo of its own.
        peak = records.max(axis=2)
    if diffusion:
        # Redistribute up to 30% of each layer. Retain a sharp image core
        # and preserve the exposure of a flat patch, including its color.
        for c in range(records.shape[2]):
            layer = records[..., c]
            layer += (.003 * diffusion) * (_spread(layer, DIFFUSION_UM / pitch) - layer)
    if bloom:
        bright = _highlights(peak, .54)
        veil = np.maximum(_spread(bright, BLOOM_UM / pitch) - bright, 0.)
        records += (.0027 * bloom) * veil[..., None]

    mono = records.shape[2] == 1
    if builtin:
        # Retain the original two Gaussian reflections, including the
        # strength-dependent multipliers at 100%, 200% and 300%.
        bright = np.maximum(peak - (.36 if mono else .78), 0)
        inner = gaussian_filter(bright, stock.halo * .32 / pitch, truncate=3.5)
        outer = gaussian_filter(bright, stock.halo / pitch, truncate=3.5)
        reflected = np.maximum(.65 * inner + .35 * outer - bright, 0) * (1 + 2 * boost)
        if mono:
            records[..., 0] += .24 * reflected
        else:
            records[..., 0] += .17 * reflected
            records[..., 1] += .025 * reflected
    elif custom:
        # The radius describes the outer reflection. Keep a tighter core
        # near the bright edge, and leave the source itself undimmed.
        bright = _highlights(peak, .18 * 2.**settings.halo_threshold)
        sigma = settings.halo_radius / pitch
        inner = _spread(bright, .32 * sigma)
        outer = _spread(bright, sigma)
        reflected = np.maximum(.65 * (inner - bright) + .35 * (outer - bright), 0.)
        reflected *= (.24 if mono else .17) * (settings.halo_amount / 70.)
        records[..., 0] += reflected
        if not mono:
            neutral = 1. - settings.halo_tint / 100.
            records[..., 1] += neutral * reflected
            records[..., 2] += neutral**2 * reflected
