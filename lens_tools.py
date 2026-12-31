"""Optical falloff, narrow color fringes, flare and a post-crop vignette."""
from dataclasses import dataclass

import numpy as np

from corrections import LUMA


def _falloff(x, y, width, height, amount, midpoint, roundness, feather, protect=0):
    """x and y are row and column vectors of absolute pixel centers."""
    dx = abs(2. * x - width)
    dy = abs(2. * y - height)
    w, h = max(1, width - 1), max(1, height - 1)
    # Zero roundness follows the original circular falloff, calibrated at
    # the farthest corner. Blend toward a rectangle or an inscribed circle.
    distance = dx * dx + dy * dy
    r2 = distance / max(1, (width - 1)**2 + (height - 1)**2)
    if roundness:
        if roundness > 0:
            shape = distance / min(w, h)**2
        else:
            shape = np.maximum((dx / w)**2, (dy / h)**2)
        r2 += (shape - r2) * (abs(roundness) / 100.)
    np.clip(r2, 0., 1., out=r2)
    if midpoint != 50 or feather != 50:
        # Rational radial warp followed by an adjustable transition between
        # the corrected center and edge. At defaults both are identities.
        r = np.sqrt(r2)
        if midpoint != 50:
            slope = 2. ** ((midpoint - 50) / 25.)
            r /= r + slope * (1. - r)
        if feather < 50:
            r -= .5
            r /= .02 + .98 * (feather / 50.)
            r += .5
            np.clip(r, 0., 1., out=r)
        elif feather > 50:
            # Broaden the transition by redistributing lift toward mid-radius.
            r += ((feather - 50) / 50.) * r * (1. - r) * (1. - 2. * r)
        np.multiply(r, r, out=r2)
    r2 *= 2. ** (abs(amount) / 2.) - 1.
    r2 += 1.
    r2 *= r2
    if amount < 0:
        np.reciprocal(r2, out=r2)
    elif protect:
        # Compress the strongest gains in stops. At maximum protection the
        # slope approaches zero at the corner and the lift is halved.
        stops = np.log2(r2)
        stops *= 1. - (.5 * protect / 100.) * (stops / max(amount, 1e-7))
        np.exp2(stops, out=r2)
    return r2


def _smooth(value):
    np.clip(value, 0., 1., out=value)
    return value * value * (3. - 2. * value)


def _defringe(rgb, radius, purple, green):
    """Find a narrow chroma peak straddling a high-contrast luminance edge."""
    r, g, b = np.moveaxis(rgb, -1, 0)
    # Green must be stronger or weaker than BOTH other channels. Using
    # chromaticity keeps a constant-color object unchanged across shading.
    peak = np.maximum(np.maximum(r, g), np.maximum(b, .002))
    chroma = np.maximum(g - np.maximum(r, b), 0.) + np.minimum(g - np.minimum(r, b), 0.)
    chroma /= peak
    if not ((purple and np.any(chroma < -.045)) or (green and np.any(chroma > .045))):
        return
    y = rgb @ LUMA
    amount = np.zeros_like(y)
    # Both flanks must have less of the same color. This protects a solid
    # green or purple subject on one side of an edge, even against white.
    for dy, dx in [(0, radius), (radius, 0), (radius, radius), (radius, -radius)]:
        ay, ax = abs(dy), abs(dx)
        h, w = y.shape
        if h <= 2*ay or w <= 2*ax:
            continue
        middle = np.s_[ay:h-ay, ax:w-ax]
        first = np.s_[ay-dy:h-ay-dy, ax-dx:w-ax-dx]
        last = np.s_[ay+dy:h-ay+dy, ax+dx:w-ax+dx]
        light, dark = y[first], y[last]
        edge = _smooth((abs(light - dark) / (np.maximum(np.maximum(light, dark), 0.) + .03) - .20) / .50)
        low = np.minimum(np.minimum(chroma[first], chroma[last]), 0.)
        high = np.maximum(np.maximum(chroma[first], chroma[last]), 0.)
        c = chroma[middle]
        spike = np.maximum(c - high, low - c)
        weight = _smooth((spike - .045) / .26) * edge
        np.maximum(amount[middle], weight, out=amount[middle])
    amount *= np.where(chroma > 0., np.float32(green / 100.), np.float32(purple / 100.))
    # Blend toward equal channels at the same Rec.2020 luminance.
    rgb += (y[..., None] - rgb) * amount[..., None]


@dataclass(frozen=True)
class LensTools:
    vignette: float = 0.
    vignette_midpoint: int = 50
    vignette_roundness: int = 0
    vignette_feather: int = 50
    vignette_protect: int = 0
    post_vignette: float = 0.
    post_midpoint: int = 50
    post_roundness: int = 0
    post_feather: int = 50
    defringe_purple: int = 0
    defringe_green: int = 0
    glare: int = 0

    @property
    def custom_vignette(self):
        return bool(self.vignette and (
            self.vignette_midpoint != 50 or self.vignette_roundness or
            self.vignette_feather != 50 or (self.vignette > 0 and self.vignette_protect)))

    @classmethod
    def from_data(cls, data):
        def option(key, default=0, minimum=0, maximum=100, *, fractional=False):
            n = data.get(key, default)
            if type(n) not in (float, int) or not minimum <= n <= maximum:
                raise ValueError(f'{key} must be between {minimum} and {maximum}.')
            if not fractional and n != int(n):
                raise ValueError(f'{key} needs a whole number.')
            return n
        lens = cls(
            vignette=option('vignette', 0, -2, 3, fractional=True),
            vignette_midpoint=option('vignette_midpoint', 50),
            vignette_roundness=option('vignette_roundness', 0, -100),
            vignette_feather=option('vignette_feather', 50),
            vignette_protect=option('vignette_protect'),
            post_vignette=option('post_vignette', 0, -2, 2, fractional=True),
            post_midpoint=option('post_midpoint', 50),
            post_roundness=option('post_roundness', 0, -100),
            post_feather=option('post_feather', 50),
            defringe_purple=option('defringe_purple'),
            defringe_green=option('defringe_green'),
            glare=option('glare'))
        if lens.custom_vignette or lens.post_vignette or lens.glare or lens.defringe_purple or lens.defringe_green:
            return lens
        return None

    def padding(self, width, height):
        if self.defringe_purple or self.defringe_green:
            return min(6, max(2, round(max(width, height) / 1360)))
        return 0

    def apply(self, rgb, x0, y0, width, height, *, infrared=False):
        """Clean a padded band in linear Rec.2020 before film exposure."""
        if infrared:
            return
        if self.defringe_purple or self.defringe_green:
            _defringe(rgb, self.padding(width, height), self.defringe_purple, self.defringe_green)
        if self.glare:
            # Remove a small neutral veil with a soft floor at black. A
            # highlight or a pixel with no shared RGB pedestal stays intact.
            minimum = np.maximum(np.minimum(np.minimum(rgb[..., 0], rgb[..., 1]), rgb[..., 2]), 0.)
            veil = .04 * self.glare / 100.
            loss = minimum * (veil / (minimum + veil))
            loss *= _smooth(1. - (rgb @ LUMA) / .85)
            rgb -= loss[..., None]

    def gain(self, x0, y0, w, h, width, height, lens_frame=None):
        """Optical correction in the original frame. Caller also scales IR noise."""
        if not self.custom_vignette:
            return None
        x = np.arange(x0, x0+w, dtype='f')[None, :] + .5
        y = np.arange(y0, y0+h, dtype='f')[:, None] + .5
        if lens_frame:
            lw, lh, left, top, cw, ch = lens_frame
            x, y = x * (cw / width) + left, y * (ch / height) + top
            width, height = lw, lh
        return _falloff(x, y, width, height, self.vignette, self.vignette_midpoint,
                        self.vignette_roundness, self.vignette_feather, self.vignette_protect)

    def finish(self, rgb, x0, y0, width, height):
        """Independent creative falloff around the center of the finished crop."""
        if not self.post_vignette:
            return
        h, w = rgb.shape[:2]
        x = np.arange(x0, x0+w, dtype='f')[None, :] + .5
        y = np.arange(y0, y0+h, dtype='f')[:, None] + .5
        gain = _falloff(x, y, width, height, self.post_vignette, self.post_midpoint,
                        self.post_roundness, self.post_feather)
        rgb *= gain[..., None]
