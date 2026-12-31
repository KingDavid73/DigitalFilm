"""Print finishing on extended linear sRGB, independent of film development."""
from functools import lru_cache

import numpy as np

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


def apply_print(rgb, settings):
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
