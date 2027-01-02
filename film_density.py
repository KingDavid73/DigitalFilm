"""Optional film density controls, applied before stock grain and scanning."""
from functools import lru_cache

import numpy as np
from scipy.ndimage import map_coordinates

from development import portra_variant
from stocks import STOCKS

DENSITY_FIELDS = ('film_toe', 'film_midtones', 'film_shoulder', 'density_color', 'density_detail')


def density_settings(data):
    enabled = data.get('density_on', True)
    if type(enabled) is not bool:
        raise ValueError('Choose whether to apply the film density controls.')
    out = {}
    for key in DENSITY_FIELDS:
        v = data.get(key, 0)
        if type(v) not in (int, float) or not -100 <= v <= 100 or int(v) != v:
            raise ValueError(f'{key} must be a whole number from -100 to 100.')
        out[key] = int(v) if enabled else 0
    return out


def _profile(key, development):
    return portra_variant(development) if key == 'portra400' else STOCKS[key]


def _reshape(stock, toe, midtones, shoulder):
    # Work in fractions of each record's available density either side of gray.
    # The two halves join at the stock's original gray with the same slope.
    table = stock.density_table
    gray = stock.gray[:, None].astype('d')
    delta = table - gray
    low, high = table.min(axis=1, keepdims=True), table.max(axis=1, keepdims=True)
    span = np.where(delta < 0, gray - low, high - gray)
    t = np.abs(delta) / span
    if midtones:
        t += (.006 * midtones) * t * (1. - t)**2
    # Shadows are denser on positive film. Preserve monotonicity even with
    # all three controls at their extremes, without expanding past the data.
    dark = delta > 0 if stock.reversal else delta < 0
    amount = np.where(dark, toe, shoulder)
    t -= np.where(amount >= 0, .0038 * amount, .009 * amount * (1. - t)) * t**2
    return (gray + np.copysign(span * t, delta)).astype('f')


@lru_cache(maxsize=32)
def _curves(key, development, toe, midtones, shoulder):
    stock = _profile(key, development)
    if not (toe or midtones or shoulder):
        return stock.density_table
    return _reshape(stock, toe, midtones, shoulder)


def _key(settings):
    return (settings.stock, settings.development, settings.film_toe,
            settings.film_midtones, settings.film_shoulder)


def density_table(stock, settings):
    if not settings or not (settings.film_toe or settings.film_midtones or settings.film_shoulder):
        return stock.density_table
    return _curves(*_key(settings))


def density_graph(settings):
    """Mean relative density over ±5 stops of record exposure around stock gray."""
    stock = _profile(settings.stock, settings.development)
    ev = np.linspace(-5., 5., 81) * np.log10(2.)
    refs = np.broadcast_to(stock.reference, stock.gray.shape)
    x = np.linspace(stock.curves[0, 0], stock.curves[-1, 0], stock.density_table.shape[1])
    limits = stock.density_table.max(axis=1) - stock.base

    def trace(table):
        curves = [(np.interp(ev+ref, x, row)-base)/span
                  for row, ref, base, span in zip(table, refs, stock.base, limits)]
        return np.mean(curves, axis=0).clip(0., 1.).round(5).tolist()
    return dict(stock=trace(stock.density_table), edit=trace(density_table(stock, settings)))


def density_scales(stock):
    """Reciprocal spans used by the CPU and OpenCL detail filters."""
    return (1. / (stock.gray - stock.base), 1. / (stock.density_table.max(axis=1) - stock.gray))


@lru_cache(maxsize=32)
def _color_weights(key, development, toe, midtones, shoulder):
    """Tabulate the relative density of neutral samples along the edited curve."""
    stock = _profile(key, development)
    table = _curves(key, development, toe, midtones, shoulder)
    bias = np.asarray(stock.reference, 'f') + np.log10(stock.sensitivity.sum(axis=1))
    low, high = stock.curves[0, 0], stock.curves[-1, 0]
    x = np.linspace(low, high, table.shape[1])
    stops = np.linspace(-4., 4., 8193)
    left, right = density_scales(stock)
    distance = np.zeros_like(stops)
    for c, w in enumerate((.25, .5, .25)):
        y = np.interp(stops + bias[c], x, table[c]) - stock.gray[c]
        distance += w * np.maximum(-y * left[c], y * right[c])
    t = np.minimum(distance * 1.5, 1.)
    return bias, (1. - 2. * t*t*(3. - 2.*t)).astype('f')


def density_color(log_h, settings):
    """Change exposure separation while respecting the stock's native color bias."""
    bias, weights = _color_weights(*_key(settings))
    # Bound the influence of a nearly missing record when metering saturated areas.
    r, g, b = (log_h[..., c] - bias[c] for c in range(3))
    floor = np.maximum(np.maximum(r, g), b) - 1.5
    level = .25 * (np.maximum(r, floor) + np.maximum(b, floor)) + .5 * np.maximum(g, floor)
    gain = map_coordinates(weights, ((level+4.)*1024.,), order=1, mode='nearest', prefilter=False)
    gain *= np.float32(.004 * settings.density_color)
    # Keep each record increasing with exposure at fixed chromaticity.
    # If g is the gain, the slope is 1 + g' * delta/(1 + .6*abs(delta)).
    # Reserve 10% slope even in the steepest interval of the sampled curve.
    peak = 1024. * float(np.abs(np.diff(weights)).max()) * (.004 * abs(settings.density_color))
    limit = .9 / (peak - .54) if peak > .54 else None
    for c, relative in enumerate((r, g, b)):
        delta = relative - level
        if limit is not None:
            # Ease the last quarter of the range into the limit without a crease.
            above = np.maximum(np.abs(delta) - .75*limit, 0.)
            delta -= np.copysign(above * (above / (above + .25*limit)), delta)
        # Temper large separations. Keep the original color on the neutral axis.
        log_h[..., c] += gain * delta / (1. + .6 * np.abs(delta))


def density_detail(developed, fine, wide, gray, left, right, amount):
    """Reshape the band between the stock's two scatter radii, before grain."""
    delta = wide - gray
    t = np.minimum(1., 1.5 * np.maximum(-delta * left, delta * right))
    weight = 1. - 2. * t*t*(3. - 2.*t)
    band = fine - wide
    # Ease the response at strong transitions to avoid an outline.
    limit = 10. * band
    developed += np.float32(.006 * amount) * weight * band / (1. + limit * limit)
