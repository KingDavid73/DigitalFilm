"""Three-way color grading and a selective HSL mixer in extended linear sRGB."""
from functools import lru_cache

import numpy as np


# Björn Ottosson's OKLab D65 transform. Use signed cube roots for wide-gamut
# inputs and compute inverse matrices before rounding to the renderer's float32.
_RGB_TO_LMS = np.array([[.4122214708, .5363325363, .0514459929],
                        [.2119034982, .6806995451, .1073969566],
                        [.0883024619, .2817188376, .6299787005]])
_ROOT_TO_LAB = np.array([[.2104542553, .7936177850, -.0040720468],
                         [1.9779984951, -2.4285922050, .4505937099],
                         [.0259040371, .7827717662, -.8086757660]])
_LMS_TO_RGB = np.linalg.inv(_RGB_TO_LMS).astype('f')
_LAB_TO_ROOT = np.linalg.inv(_ROOT_TO_LAB).astype('f')
_RGB_TO_LMS = _RGB_TO_LMS.astype('f')
_ROOT_TO_LAB = _ROOT_TO_LAB.astype('f')

# These wheel positions map to OKLab hue angles of the corresponding sRGB
# swatches. Interpolate through the next red to close the circle.
_WHEEL = (0., 30., 60., 120., 180., 240., 270., 300., 360.)
_ANGLES = (29.23, 52.78, 109.77, 142.50, 194.77, 264.05, 293.77, 328.36, 389.23)
_STEPS = 2048


def _smooth(x):
    t = np.clip(x, 0., 1.)
    return t*t*(3. - 2.*t)


def _band_weights():
    # Each pair of neighbors shares one smooth transition and sums to one.
    # A small plateau keeps each reference patch entirely in its own band.
    angle = np.linspace(-180., 180., _STEPS + 1)
    angle[angle < _ANGLES[0]] += 360.
    pos = np.interp(angle, _ANGLES, np.arange(9))
    left = pos.astype(int)
    mix = _smooth((pos - left - .08) / .84)
    weights = np.zeros((_STEPS + 1, 8), dtype='f')
    weights[np.arange(len(pos)), left] = 1. - mix
    weights[np.arange(len(pos)), (left + 1) % 8] = mix
    return weights


_WEIGHTS = _band_weights()


def _position(lab):
    a, b = lab[..., 1], lab[..., 2]
    angle = np.arctan2(b, a) * (_STEPS / (2. * np.pi)) + _STEPS / 2
    # Hue becomes unstable in neutral tones. Fade every mixer control,
    # including lightness, before color noise can cause large tonal changes.
    protection = _smooth((np.hypot(a, b) - .003) / .032)
    return np.clip(angle, 0., _STEPS), protection


def _sample(table, position):
    index = np.minimum(position.astype(np.int32), _STEPS - 1)
    fraction = position - index.astype('f')
    if table.ndim == 2:
        fraction = fraction[..., None]
    low = np.take(table, index, axis=0)
    return low + fraction * (np.take(table, index + 1, axis=0) - low)


def band_mask(rgb, index):
    """Return the selected band's influence on the pre-grade linear image."""
    lab = np.cbrt(rgb @ _RGB_TO_LMS.T) @ _ROOT_TO_LAB.T
    angle, weight = _position(lab)
    return weight * _sample(_WEIGHTS[:, index], angle)


def pick_band(rgb):
    """Pick the dominant weighted band of a small pre-grade sample."""
    lab = np.cbrt(rgb @ _RGB_TO_LMS.T) @ _ROOT_TO_LAB.T
    angle, weight = _position(lab)
    votes = _sample(_WEIGHTS, angle) * weight[..., None]
    totals = votes.reshape(-1, 8).sum(axis=0)
    return int(totals.argmax()) if totals.sum() > .02 * weight.size else None


@lru_cache(maxsize=32)
def _grade(hues, amounts, balance, overlap, strength):
    """Tabulate split toning by pre-grade lightness with no lightness shift."""
    light = np.linspace(0., 1., _STEPS + 1)
    x = light + .18 * balance / 100.
    width = .04 + .27 * overlap / 100.
    shadows = 1. - _smooth((x - .36 + width) / (2. * width))
    highlights = _smooth((x - .76 + width) / (2. * width))
    masks = np.stack((shadows, 1. - shadows - highlights, highlights), axis=-1)
    angle = np.deg2rad(np.interp(hues, _WHEEL, _ANGLES))
    vectors = np.column_stack((np.cos(angle), np.sin(angle))) * np.asarray(amounts)[:, None]
    # Taper toward absolute black and paper white. Leave out-of-range
    # lightness intact for subsequent adjustments and output conversion.
    envelope = 4. * light * (1. - light) * (.105 * strength / 10000.)
    chroma = (masks @ vectors) * envelope[:, None]
    return (chroma @ _LAB_TO_ROOT[:, 1:].T).astype('f')


def _mix(lab, hsl):
    # Interpolate the slider values, then rotate and scale the original
    # chroma vector. Each pixel belongs to the same bands for all three edits.
    angle, weight = _position(lab)
    table = _WEIGHTS @ np.asarray(hsl, dtype='f')
    controls = _sample(table, angle)
    controls *= weight[..., None]
    shift, sat, lum = np.moveaxis(controls, -1, 0)
    light, a, b = np.moveaxis(lab, -1, 0)
    theta = np.deg2rad(shift)
    gain = 1. + .01 * sat
    real = np.cos(theta) * gain - 1.
    imag = np.sin(theta) * gain
    delta = np.empty_like(lab)
    delta[..., 0] = .006 * lum * np.maximum(light * (1. - light), 0.)
    delta[..., 1] = a * real - b * imag
    delta[..., 2] = a * imag + b * real
    return delta @ _LAB_TO_ROOT.T


def apply_color(rgb, settings):
    """Apply HSL and wheel changes independently from the same source."""
    grade = settings.grade_strength and any(settings.grade_amounts)
    mix = any(any(row) for row in settings.hsl)
    if not (grade or mix):
        return rgb

    root = np.cbrt(rgb @ _RGB_TO_LMS.T)
    lab = root @ _ROOT_TO_LAB.T
    delta = _mix(lab, settings.hsl) if mix else None
    if grade:
        table = _grade(tuple(settings.grade_hues), tuple(settings.grade_amounts),
                       settings.grade_balance, settings.grade_overlap, settings.grade_strength)
        tint = _sample(table, np.clip(lab[..., 0], 0., 1.) * _STEPS)
        if mix:
            delta += tint
        else:
            delta = tint

    # Carry only the change through the inverse transform. The factored
    # difference of cubes leaves every untargeted pixel bit-for-bit intact.
    delta *= 3. * root * (root + delta) + delta * delta
    return rgb + delta @ _LMS_TO_RGB.T
