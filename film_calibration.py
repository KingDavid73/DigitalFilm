"""Optional gray-card alignment and local scan-reference calibration."""
from functools import lru_cache
from math import log10

import numpy as np

from stocks import STOCKS

# Kodak's Status M red reading for a normally exposed gray card, standard process.
# Portra 400 E-4050 p. 3, Gold 200 E-7022 p. 2, Ektar 100 E-4046 p. 3.
# We target the center of each published guidance interval. See PROCESS.md.
GRAY_RANGES = {'portra400': (.77, .87), 'gold200': (.85, 1.05), 'ektar100': (.77, .87)}
KNOTS = (0, 64, 128, 192, 255)


def calibration_settings(data):
    on = data.get('calibration_on', True)
    if type(on) is not bool:
        raise ValueError('Choose whether to use calibration.')
    curve = data.get('calibration_curve', ())
    if (not isinstance(curve, (list, tuple)) or len(curve) not in (0, 15)
            or any(type(x) is not int or not 0 <= x <= 255 for x in curve)
            or any(curve[i-1] > curve[i] for i in range(1, len(curve)) if i % 5)):
        raise ValueError('Use five ordered calibration points per channel.')
    out = dict(calibration_curve=tuple(curve) if on else ())
    for key in ('calibration_amount', 'calibration_stock'):
        v = data.get(key, 0)
        if type(v) not in (int, float) or not 0 <= v <= 100 or int(v) != v:
            raise ValueError('Use a whole calibration percentage from 0 to 100.')
        out[key] = int(v) if on else 0
    return out


@lru_cache(maxsize=3)
def card_ev(key):
    stock = STOCKS[key]
    target = sum(GRAY_RANGES[key]) / 2.
    row = stock.density_table[0]
    exposure = np.interp(target, row, np.linspace(stock.curves[0, 0], stock.curves[-1, 0], row.size))
    return float((exposure - stock.reference) / log10(2))


def stock_info(key):
    if key not in GRAY_RANGES:
        return None
    return dict(range=GRAY_RANGES[key], ev=card_ev(key), original=float(STOCKS[key].gray[0]))


def calibration_ev(settings):
    if settings and settings.calibration_stock and settings.stock in GRAY_RANGES:
        return card_ev(settings.stock) * (.01 * settings.calibration_stock)
    return 0.


@lru_cache(maxsize=16)
def _offsets(curve, mono):
    # Fit in the display coordinates used to pick samples. Store the change
    # in linear units so wide-gamut TIFF channels can keep their headroom.
    linear = np.linspace(0., 1., 16385)
    encoded = 255. * np.where(linear <= .0031308, linear*12.92, 1.055*linear**(1./2.4)-.055)
    rows = np.reshape(curve, (3, 5))
    if mono:
        rows = np.tile(np.array([.2126, .7152, .0722]) @ rows, (3, 1))
    output = np.array([np.interp(encoded, KNOTS, row) for row in rows]) / 255.
    decoded = np.where(output <= .04045, output/12.92, ((output+.055)/1.055)**2.4)
    return (decoded-linear).astype('f')


def match_scan(rgb, settings, mono):
    if not settings.calibration_amount or not settings.calibration_curve:
        return rgb
    if settings.calibration_curve == KNOTS * 3:
        return rgb
    gain = np.float32(.01 * settings.calibration_amount * min(1., settings.strength))
    result = rgb.copy()
    for c, table in enumerate(_offsets(settings.calibration_curve, mono)):
        x = np.clip(rgb[..., c] * (len(table)-1), 0., len(table)-1)
        i = np.minimum(x.astype('i4'), len(table)-2)
        delta = table[i] + (x - i.astype('f')) * (table[i+1]-table[i])
        result[..., c] += gain * delta
    return result
