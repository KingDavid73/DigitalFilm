"""Optional emulsion structure controls in film coordinates, before scanning."""
from math import hypot

import numpy as np
from scipy.ndimage import gaussian_filter


STRUCTURE = {
    'grain_size': (100, 50, 200),
    'grain_clump': (0, 0, 100),
    'grain_tone': (0, -100, 100),
    'dye_spread': (0, 0, 100),
    'film_detail': (0, -100, 100),
}


def structure_settings(data):
    enabled = data.get('structure_on', True)
    if type(enabled) is not bool:
        raise ValueError('Choose whether to use emulsion structure.')
    edit = {}
    for key, (default, lo, hi) in STRUCTURE.items():
        v = data.get(key, default)
        if type(v) not in (int, float) or not lo <= v <= hi or int(v) != v:
            raise ValueError(f'{key} must be a whole percentage from {lo} to {hi}.')
        edit[key] = int(v) if enabled else default
    return edit


def grain_geometry(stock, settings, pitch):
    """Change sampled sites per pixel without resizing the negative or halos."""
    if settings.grain_size != 100:
        pitch = pitch * 100. / settings.grain_size
    radius = stock.cloud
    if settings.dye_spread:
        # Additional independent spatial integration of neighboring dye clouds.
        radius = hypot(radius, .01 * settings.dye_spread * stock.blur)
    return pitch, radius


def clump_sigma(stock, pitch):
    # Mix the strength of the latent fluctuations over several nearby clouds.
    return min(16., 2.5 * stock.cloud / pitch)


def clump_field(noise, stock, pitch, amount):
    """Correlated positive gains. Preserve expected grain power before diffusion."""
    sigma = clump_sigma(stock, pitch)
    radius = int(3.5 * sigma + .5)
    weights = np.exp(-.5 * (np.arange(-radius, radius + 1) / sigma)**2)
    weights /= weights.sum()
    # A separable 2D Gaussian reduces white-noise RMS by sum(w**2).
    z = gaussian_filter(noise, sigma, truncate=3.5)
    z /= np.float32(weights @ weights)
    spread = np.float32(.007 * amount)
    # E[exp(2*s*Z - 2*s*s)] = 1 for unit normal Z. Bound extreme clusters.
    z = np.clip(z, -3., 3.)
    return np.exp(z * spread - spread * spread)


def tone_scale(stock, amount):
    """Signed gain per density unit, reversing the sign for positive film."""
    slopes = (stock.base - stock.gray if stock.reversal else np.asarray(stock.gamma, 'f'))
    return np.float32(.009 * amount) / slopes


def grain_modulation(layers, stock, settings, field):
    """One envelope per record from the developed but still grainless image."""
    if not settings.grain_tone:
        return [field] * len(layers)
    gains = []
    for layer, pivot, slope in zip(layers, stock.gray, tone_scale(stock, settings.grain_tone)):
        gain = 1. + np.clip((layer - pivot) * slope, -.9, .9)
        if field is not None:
            gain *= field
        gains.append(gain)
    return gains


def shape_detail(density, layer, edge, wide, base, capacity, settings):
    """Shape density detail before grain. Flat patches retain their stock curves."""
    p = np.clip((layer - base) * np.float32(1. / capacity), 0., 1.)
    # Limit extra edge contrast at the extremes of the density curve.
    if settings.film_detail > 0:
        gain = np.float32(.0038 * settings.film_detail)
        density += gain * (4. * p * (1. - p)) * edge
    elif settings.film_detail < 0:
        density += np.float32(-.005 * settings.film_detail) * (wide - density)
    if settings.dye_spread:
        # The broad stock-specific scatter response has more influence in
        # high-density areas. A sharp core remains even at maximum spread.
        density += np.float32(.0065 * settings.dye_spread) * (.55 + .45 * p) * (wide - density)
