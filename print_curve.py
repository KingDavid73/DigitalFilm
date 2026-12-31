"""Print finishing on extended linear sRGB, independent of film development."""
from functools import lru_cache

import numpy as np
from scipy.interpolate import PchipInterpolator

from corrections import SRGB_LUMA


_GRAY = .18
_PIVOT = _GRAY**.5
_STEPS = 8192  # Uniform samples of sqrt(Y) through two stops above white.


def _segment(t, left, right):
    """Monotone rational quadratic with positive slopes at both ends."""
    cross = t * (1. - t)
    return (t*t + left*cross) / (1. + (left + right - 2.)*cross)


@lru_cache(maxsize=64)
def _curve(black, white, toe, contrast, shoulder):
    """Join two smooth segments at 18% gray with a common midtone slope."""
    x = np.linspace(0., 2., 2*_STEPS + 1)
    mid_slope = 2.**(contrast / 100.)

    # A positive black point maps up to 1% input luminance to paper black.
    # For the opposite direction, open low tones while keeping black fixed.
    start = .001 * max(black, 0)
    low = np.clip((x - start) / (_PIVOT - start), 0., 1.)
    low += .025 * max(-black, 0) * (low * (1. - low))**2
    light = _PIVOT * _segment(low, 2.**(-toe / 50.), mid_slope * (_PIVOT - start) / _PIVOT)

    # Positive shoulder rolls off progressively into extended highlights.
    # Convert the shared slope to each segment's local scale before joining.
    end = 1. - .0018*white + shoulder * (.003 if shoulder > 0 else .0014)
    scale = (1. - _PIVOT) / (end - _PIVOT)
    high = np.clip((x - _PIVOT) / (end - _PIVOT), 0., 1.)
    end_slope = 2.**(-shoulder / (50. if shoulder > 0 else 150.))
    light += (1. - _PIVOT) * _segment(high, mid_slope / scale, end_slope)
    tail = scale * end_slope
    light += tail * np.maximum(x - end, 0.)
    table = light.astype('f')
    table.flags.writeable = False
    return table, tail


def _lookup(gray, table, tail):
    light = np.sqrt(np.maximum(gray, 0.))
    pos = np.minimum(light, 2.) * _STEPS
    index = np.minimum(pos.astype(np.int32), len(table) - 2)
    mapped = table[index]
    mapped += (table[index + 1] - mapped) * (pos - index.astype('f'))
    mapped += tail * np.maximum(light - 2., 0.)
    return mapped * mapped


def parse_points(points):
    """An empty curve is identity. Use the same 8-bit grid as the editor."""
    if not isinstance(points, (tuple, list)) or len(points) > 12:
        raise ValueError('Choose up to 12 curve points.')
    result = []
    for point in points:
        if (not isinstance(point, (tuple, list)) or len(point) != 2
                or any(type(v) is not int or not 0 <= v <= 255 for v in point)):
            raise ValueError('Curve points need whole input and output levels from 0 to 255.')
        x, y = point
        if result and (x <= result[-1][0] or y < result[-1][1]):
            raise ValueError('Keep curve points ordered from shadows to highlights.')
        result.append((x, y))
    if result and (result[0][0] != 0 or result[-1][0] != 255):
        raise ValueError('Keep both endpoints on the curve.')
    return tuple(result) if any(x != y for x, y in result) else ()


@lru_cache(maxsize=32)
def _points_table(points):
    x, y = np.asarray(points, dtype=float).T / 255.
    curve = PchipInterpolator(x, y)
    # Retain separation above white and avoid extrapolating the cubic.
    ramp = np.linspace(0., 1., _STEPS + 1)
    return curve(ramp).astype('f'), float(np.clip(curve.derivative()(1.), .1, 2.))


def _point_curve(rgb, points):
    table, tail = _points_table(points)
    r, g, b = np.moveaxis(rgb, -1, 0)
    gray = g + SRGB_LUMA[0] * (r - g) + SRGB_LUMA[2] * (b - g)
    light = np.sqrt(np.maximum(gray, 0.))
    pos = np.minimum(light, 1.) * _STEPS
    i = np.minimum(pos.astype('i'), _STEPS - 1)
    mapped = table[i] + (table[i+1] - table[i]) * (pos - i.astype('f'))
    mapped += tail * np.maximum(light - 1., 0.)
    target = mapped * mapped
    # A raised black endpoint adds neutral light. Scaling all chroma by
    # target / gray there would blow up near-black noise.
    scale = np.divide(mapped - table[0], light, out=np.ones_like(gray), where=light > 0.)
    out = (rgb - gray[..., None]) * (scale * scale)[..., None]
    out += np.where(gray >= 0., target, gray)[..., None]
    return out


def apply_print(rgb, settings):
    result = _print_controls(rgb, settings)
    return _point_curve(result, settings.tone_curve) if settings.tone_curve else result


def _print_controls(rgb, settings):
    """Shape luminance with one gain per pixel, then add neutral paper fade."""
    black, white = settings.black_point, settings.white_point
    toe, mid, shoulder = settings.print_toe, settings.print_contrast, settings.print_shoulder
    fade = settings.print_fade
    shadows = bool(black or toe or mid)
    lights = bool(white or shoulder or mid)
    if not (shadows or lights or fade):
        return rgb

    r, g, b = np.moveaxis(rgb, -1, 0)
    gray = g + SRGB_LUMA[0] * (r - g) + SRGB_LUMA[2] * (b - g)
    target = gray
    # Work with color differences to keep neutral ramps exactly ordered.
    out = rgb - gray[..., None]
    if shadows or lights:
        mapped = _lookup(gray, *_curve(black, white, toe, mid, shoulder))
        # Bound interpolation roundoff on either side of the exact gray anchor.
        # Preserve untouched tones and negative luminance for wide gamut.
        if shadows:
            target = np.where((gray > 0.) & (gray < _GRAY), np.minimum(mapped, _GRAY), gray)
        if lights:
            target = np.where(gray > _GRAY, np.maximum(mapped, _GRAY), target)
        if black > 0:
            target = np.where((gray > 0.) & (gray <= (.001*black)**2), 0., target)
        del mapped
        gain = np.divide(target, gray, out=np.ones_like(gray), where=gray > 0.)
        out *= gain[..., None]
        del gain
    if fade:
        # Add floor * (1 - Y / gray)^2 up to middle gray. Expand in
        # positive coefficients to keep float32 ramps ordered near black.
        floor = (.002*fade)**2
        faded = floor + target * (1. - 2.*floor/_GRAY + target * (floor/_GRAY**2))
        target = np.where((target >= 0.) & (target < _GRAY), np.minimum(faded, _GRAY), target)
    out += target[..., None]
    return out


def preview_curve(settings):
    """Sample the applied print curve in square-root units for the editor."""
    y = np.linspace(0., 1., 65, dtype='f')**2
    ramp = np.repeat(y[:, None], 3, axis=1)
    printed = apply_print(ramp, settings)
    if printed is ramp:
        return ''
    light = np.sqrt(np.clip(printed[:, 0], 0., 1.))
    return ' '.join(map(str, np.rint(1000 * light).astype(int)))
