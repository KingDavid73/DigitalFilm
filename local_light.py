"""Lens falloff and one elliptical exposure mask in linear camera light."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class LocalLight:
    vignette: float
    subject_enabled: bool
    subject_x: float
    subject_y: float
    radius_x: float
    radius_y: float
    feather: float
    subject_ev: float
    background_ev: float
    # Safe canvas dimensions and the selected crop in its native pixels.
    lens_frame: tuple[int, int, int, int, int, int] | None = None

    @classmethod
    def from_data(cls, data):
        def number(key, default, lo, hi):
            value = data.get(key, default)
            if type(value) not in (int, float) or not lo <= value <= hi:
                raise ValueError(f'{key} must be between {lo} and {hi}.')
            return float(value)

        enabled = data.get('subject_enabled', False)
        if type(enabled) is not bool:
            raise ValueError('Subject exposure must be on or off.')
        light = cls(
            vignette=number('vignette', 0, -2, 3),
            subject_enabled=enabled,
            subject_x=number('subject_x', .5, 0, 1),
            subject_y=number('subject_y', .5, 0, 1),
            radius_x=number('radius_x', .25, .03, 1),
            radius_y=number('radius_y', .35, .03, 1),
            feather=number('feather', 65, 0, 100),
            subject_ev=number('subject_ev', 0, -2, 2),
            background_ev=number('background_ev', 0, -2, 2))
        if light.vignette or enabled and (light.subject_ev or light.background_ev):
            return light
        return None

    def _subject_gain(self, x, y, width, height):
        if self.subject_ev == self.background_ev:
            return np.float32(2. ** self.subject_ev)
        rx, ry = self.radius_x * width, self.radius_y * height
        u = (x - self.subject_x * width) / rx
        v = (y - self.subject_y * height) / ry
        t = u*u + v*v
        if self.feather:
            # The feather extends inward from the ellipse outline.
            np.sqrt(t, out=t)
            np.subtract(1., t, out=t)
            t /= max(1e-7, self.feather / 100.)
        else:
            # Approximate signed distance in pixels using the local gradient
            # of r². Even a hard edge gets a 1.5 pixel transition on each axis.
            gradient = (u/rx)**2 + (v/ry)**2
            np.sqrt(gradient, out=gradient)
            np.maximum(gradient, 1e-12, out=gradient)
            np.subtract(1., t, out=t)
            t /= gradient
            t *= 1. / 3.
            t += .5
        np.clip(t, 0., 1., out=t)
        t *= t * (3. - 2. * t)
        # Interpolate in stops so the midpoint is the mean exposure in EV.
        t *= self.subject_ev - self.background_ev
        t += self.background_ev
        return np.exp2(t, out=t)

    def apply(self, rgb, x0, y0, width, height):
        """Scale a linear RGB band in place. Return gain for the IR noise floor."""
        h, w = rgb.shape[:2]
        # Global pixel centers keep previews, padded bands and detail crops aligned.
        x = np.arange(x0, x0 + w, dtype='f')[None, :] + .5
        y = np.arange(y0, y0 + h, dtype='f')[:, None] + .5
        gain = np.float32(1.)
        if self.vignette:
            # Approximate cos⁴ light falloff using distance from the optical
            # center. Calibrate the reciprocal gain at the four corner pixels.
            # Cropping off-center must not move the optical center. Only
            # the lens correction uses the original canvas coordinates.
            if self.lens_frame:
                lw, lh, left, top, cw, ch = self.lens_frame
                lx, ly = x * (cw / width) + left, y * (ch / height) + top
            else:
                lw, lh, lx, ly = width, height, x, y
            corner = max((lw - 1)**2 + (lh - 1)**2, 1) / 4.
            gain = (lx - lw/2)**2 + (ly - lh/2)**2
            gain *= (2. ** (abs(self.vignette) / 2) - 1.) / corner
            gain += 1.
            gain *= gain
            if self.vignette < 0:
                np.reciprocal(gain, out=gain)
        if self.subject_enabled and (self.subject_ev or self.background_ev):
            subject = self._subject_gain(x, y, width, height)
            if self.vignette:
                gain *= subject
            else:
                gain = subject
        rgb *= gain[..., None]
        return gain
