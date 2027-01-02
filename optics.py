"""Light spread on the film plane, operating on linear exposure records."""
from math import sqrt

import numpy as np
from scipy.ndimage import gaussian_filter, uniform_filter


# Nominal Gaussian sigmas in microns on the virtual film. These are creative
# controls. The Stock setting retains the original per-stock reflection model.
BLOOM_UM = 96.
DIFFUSION_UM = 28.

# Default, minimum and maximum, as presented to the editor.
SCATTER_FIELDS = {
    'scatter_amount': (0, 0, 200),
    'scatter_radius': (100, 25, 200),
    'scatter_color': (60, 0, 100),
    'scatter_backing': (100, 0, 100),
    'scatter_threshold': (0, -2, 4),
}


def scatter_settings(data):
    enabled = data.get('scatter_on', True)
    if type(enabled) is not bool:
        raise ValueError('Choose whether to use light scattering.')
    result = {}
    for key, (default, lo, hi) in SCATTER_FIELDS.items():
        value = data.get(key, default)
        if type(value) not in (int, float) or not lo <= value <= hi or int(value) != value:
            raise ValueError(f'{key} must be a whole number from {lo} to {hi}.')
        result[key] = int(value) if enabled else default
    return result


# Estimated outer sigma in microns and fraction of returned light absorbed.
# These are creative profile settings, not measured coating specifications.
_RETURN = {
    'Portra400': (85., .84), 'Gold200': (92., .76), 'Pro400H': (88., .86),
    'Ektar100': (72., .9), 'EktachromeE100': (68., .94), 'Velvia50': (65., .95),
    'CineStill800T': (112., .04), 'SwitchAzure': (97., .45), 'Phoenix200': (102., .19),
    'AerochromeRGB': (97., .68), 'IR590-Aerochrome1443': (97., .68),
    'IR590-Rose': (97., .68), 'HighSpeedIR-RGB': (116., .02), 'IR590-HIE': (116., .02),
    'TriX400': (82., .75), 'HP5Plus': (88., .77), 'Delta3200': (99., .7),
    'LomoRedscaleXR': (94., .57), 'RevologKolor': (92., .76),
}


def _profile(stock, pitch, settings):
    fallback = (90., .8) if not stock.infrared else (97., .72)
    radius, absorption = _RETURN.get(stock.slug, fallback)
    scale = .01 * settings.scatter_radius / pitch
    core = max(16., 2.8 * stock.blur) * scale
    return core, radius * scale, 1. - .01 * settings.scatter_backing * absorption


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
    if settings.scatter_amount:
        core, radius, _ = _profile(stock, film_pitch, settings)
        support = max(support, _support(core), _support(radius),
                          _support(.76 * radius), _support(.56 * radius))
    return max(0, support - int(3.5 * stock.halo / film_pitch))


def _highlights(peak, threshold):
    # Ease into the threshold from above, preserving flat walls and skies.
    excess = np.maximum(peak - threshold, 0.)
    excess *= excess / (excess + .15 * threshold)
    return excess


def _scatter_layer(layer, c, mono, bright, relative, specular, profile, settings):
    """Compute the change from one unmodified film record and the shared peak."""
    core, radius, returned = profile
    source = bright
    if not mono and settings.scatter_color:
        # Interpolate between achromatic excitation and the original record's
        # share of the highlight. A saturated source can bleed its own hue.
        source = bright + (.01 * settings.scatter_color) * (np.maximum(layer, 0.) * relative - bright)

    # Spread the strongest highlights in the emulsion itself. The soft core
    # redistributes light across the edge. Never subtract a missing color.
    narrow = source * specular
    near = _spread(narrow, core * (1., .9, .8)[c]) - narrow
    np.maximum(near, -np.maximum(layer, 0.), out=near)
    near *= .065

    # Broader return through the support. Longer wavelengths penetrate farther
    # in the model. Remove the flat-field component already in the stock curve.
    outer = _spread(source, radius * (1., .76, .56)[c])
    outer -= source
    np.maximum(outer, 0., out=outer)
    outer *= returned * (.12 if mono else (.15, .052, .018)[c])
    near += outer
    near *= .01 * settings.scatter_amount
    return near


def apply_optics(records, pitch, stock, boost, settings):
    """Modify the reconstructed records in place, before density and grain."""
    mode = settings.halation if settings else 'stock'
    builtin = mode == 'stock' and stock.halo
    custom = mode == 'custom' and settings.halo_amount
    bloom = settings and settings.bloom
    diffusion = settings and settings.diffusion
    scatter = settings and settings.scatter_amount
    mono = records.shape[2] == 1
    if builtin or custom or bloom or scatter:
        # Capture the source once so diffusion cannot weaken a point light
        # and the bloom never generates a second halo of its own.
        peak = records.max(axis=2)
    if scatter:
        threshold = .18 * 2.**settings.scatter_threshold
        bright = _highlights(peak, threshold)
        profile = _profile(stock, pitch, settings)
        relative = bright / np.maximum(peak, threshold) if settings.scatter_color and not mono else None
        specular = .45 + .55 * bright / (bright + .48)
    if diffusion or scatter:
        # Read the same original record for both effects, before adding bloom
        # or the legacy reflection. None of the paths feeds another.
        for c in range(records.shape[2]):
            layer = records[..., c]
            if scatter:
                delta = _scatter_layer(layer, c, mono, bright, relative, specular, profile, settings)
            if diffusion:
                layer += (.003 * diffusion) * (_spread(layer, DIFFUSION_UM / pitch) - layer)
            if scatter:
                layer += delta
    if bloom:
        bright = _highlights(peak, .54)
        veil = np.maximum(_spread(bright, BLOOM_UM / pitch) - bright, 0.)
        records += (.0027 * bloom) * veil[..., None]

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
