"""Lens falloff and feathered local masks in linear camera light."""
from colorsys import hsv_to_rgb
from dataclasses import dataclass
from functools import lru_cache
from math import cos, hypot, radians, sin

import numpy as np

from corrections import (LUMA, REC2020_TO_XYZ, SRGB_LUMA, SRGB_TO_2020,
                         detail_radii, detail_signal, illuminant)


def _number(data, key, default, lo, hi):
    value = data.get(key, default)
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f'{key} must be between {lo} and {hi}.')
    return float(value)


def _smooth(t):
    np.clip(t, 0., 1., out=t)
    t *= t * (3. - 2. * t)
    return t


def _ellipse(dx, dy, rx, ry, angle, feather):
    # Rotate displacements in pixels before normalizing by the two radii.
    if angle:
        a = radians(angle)
        c, s = cos(a), sin(a)
        dx, dy = c*dx + s*dy, c*dy - s*dx
    u, v = dx / rx, dy / ry
    t = u*u + v*v
    if feather:
        np.sqrt(t, out=t)
        np.subtract(1., t, out=t)
        t /= max(1e-7, feather / 100.)
    else:
        # Approximate signed distance with the local gradient of r².
        # Even a hard edge gets a 1.5 pixel transition on each axis.
        if min(rx, ry) < .001:
            # Extreme recrops can reduce one axis far below a pixel.
            gradient = np.hypot(u/rx, v/ry)
        else:
            gradient = (u/rx)**2 + (v/ry)**2
            np.sqrt(gradient, out=gradient)
        np.maximum(gradient, 1e-12, out=gradient)
        np.subtract(1., t, out=t)
        t /= gradient
        t *= 1. / 3.
        t += .5
    return _smooth(t)


@dataclass(frozen=True)
class Mask:
    type: str
    enabled: bool
    invert: bool
    x: float
    y: float
    rx: float
    ry: float
    angle: float
    x1: float
    y1: float
    x2: float
    y2: float
    feather: float
    low: float
    high: float
    softness: float
    ev: float
    outside: float
    contrast: float
    highlights: float
    shadows: float
    clarity: float
    warmth: float
    tint: float
    saturation: float

    @classmethod
    def from_data(cls, data):
        if not isinstance(data, dict) or data.get('type') not in ('radial', 'linear'):
            raise ValueError('Choose a radial or linear mask.')
        kind = data['type']
        enabled, invert = data.get('enabled', True), data.get('invert', False)
        if type(enabled) is not bool or type(invert) is not bool:
            raise ValueError('Mask switches must be on or off.')
        low = _number(data, 'low', 0, 0, 100)
        high = _number(data, 'high', 100, low, 100)
        # A recrop can move the center, axes or endpoints beyond the frame.
        coords = {'x': .5, 'y': .5, 'x1': .5, 'y1': .25, 'x2': .5, 'y2': .75}
        adjustments = ('contrast', 'highlights', 'shadows', 'clarity', 'warmth', 'tint', 'saturation')
        return cls(
            type=kind, enabled=enabled, invert=invert, low=low, high=high,
            softness=_number(data, 'softness', 10, 0, 100),
            rx=_number(data, 'rx', .25, 1e-8, 10000),
            ry=_number(data, 'ry', .35, 1e-8, 10000),
            angle=_number(data, 'angle', 0, -180, 180),
            feather=_number(data, 'feather', 65 if kind == 'radial' else 100, 0, 100),
            ev=_number(data, 'ev', 0, -2, 2),
            outside=_number(data, 'outside', 0, -2, 2),
            **{key: _number(data, key, value, -10000, 10000) for key, value in coords.items()},
            **{key: _number(data, key, 0, -100, 100) for key in adjustments})

    @property
    def active(self):
        return self.enabled and any((self.ev, self.outside, self.contrast, self.highlights,
                                     self.shadows, self.clarity, self.warmth, self.tint, self.saturation))

    def shape(self, x, y, width, height):
        if self.type == 'radial':
            t = _ellipse(x - self.x * width, y - self.y * height,
                         self.rx * width, self.ry * height, self.angle, self.feather)
        else:
            dx, dy = (self.x2-self.x1)*width, (self.y2-self.y1)*height
            length = hypot(dx, dy)
            if not length:
                return np.zeros((len(y), x.size), 'f')
            # A plane through the midpoint, perpendicular to the drag line.
            u = x - (self.x1+self.x2)*width/2
            v = y - (self.y1+self.y2)*height/2
            distance = u*(dx/length) + v*(dy/length)
            t = _smooth(.5 - distance / max(1.5, self.feather * length / 100.))
        if self.invert:
            np.subtract(1., t, out=t)
        return t

    def tonal_range(self, light):
        # Fall off just outside the interval. Open ends include clipped values.
        if self.softness < 1e-6:
            return ((light >= self.low) & (light <= self.high)).astype('f')
        weight = 1.
        if self.low:
            weight = _smooth(1. + (light - self.low) / self.softness)
        if self.high < 100:
            weight *= _smooth(1. + (self.high - light) / self.softness)
        return weight


def _luminance(rgb, weights):
    r, g, b = np.moveaxis(rgb, -1, 0)
    return g + weights[0]*(r - g) + weights[2]*(b - g)


def _color(rgb, fields, weights):
    """Normalize the temperature and tint gains on a gray patch."""
    if 'warmth' in fields or 'tint' in fields:
        warm = .36 * fields.get('warmth', 0.)
        tint = .40 * fields.get('tint', 0.)
        red, blue = np.exp2(tint + warm), np.exp2(tint - warm)
        gain = 1. / (1. + weights[0]*(red - 1.) + weights[2]*(blue - 1.))
        rgb[..., 0] *= gain * red
        rgb[..., 1] *= gain
        rgb[..., 2] *= gain * blue
    if 'saturation' in fields:
        amount = fields['saturation']
        gray = _luminance(rgb, weights)
        # Limit increased chroma at the lower gamut boundary. Retain highlights
        # above display white for later film development or output compression.
        low = rgb.min(axis=2)
        limit = np.maximum(0., low) / np.maximum(gray - low, 1e-7)
        amount = np.clip(amount, -1., limit)
        for channel in np.moveaxis(rgb, -1, 0):
            channel += amount * (channel - gray)
    return rgb


@lru_cache(maxsize=128)
def _source_color(temperature, hue, strength, infrared):
    """Relative light in the surface's linear RGB basis, with a 5600 K reference."""
    weights = SRGB_LUMA if infrared else LUMA
    basis = REC2020_TO_XYZ @ SRGB_TO_2020 if infrared else REC2020_TO_XYZ
    # Light emission goes in the opposite direction to white balance.
    color = np.linalg.solve(basis, illuminant(temperature))
    color /= np.linalg.solve(basis, illuminant(5600))
    np.maximum(color, 0., out=color)
    color /= weights @ color
    if strength:
        # Map the displayed hue into the working primaries. Model a small
        # amount of leakage, then scale optical density with gel strength.
        swatch = np.array(hsv_to_rgb(hue / 360., 1., 1.))
        swatch = np.where(swatch <= .04045, swatch / 12.92, ((swatch + .055) / 1.055)**2.4)
        bands = swatch if infrared else SRGB_TO_2020 @ swatch
        transmission = (.025 + .975 * bands / bands.max()) ** (strength / 100.)
        # Partially compensate for a dense gel without restoring every
        # surface to its previous luminance or canceling a mismatched lamp.
        color *= transmission * min(1.85, (weights @ transmission)**-.5)
    return tuple(np.float32(v - 1.) for v in color)


def _illuminate(rgb, sources):
    # Each source replaces part of the neutral illumination. Sum their
    # contributions before multiplying by the surface's recorded response.
    # No light can paint a missing channel onto a perfectly black pixel.
    for i, channel in enumerate(np.moveaxis(rgb, -1, 0)):
        gain = 1.
        for share, change in sources:
            gain = gain + share * change[i]
        channel *= gain


@dataclass(frozen=True)
class Studio:
    """Directional dodge and burn over a soft, user-positioned ellipsoid."""
    style: str
    amount: float
    side: str
    x: float
    y: float
    rx: float
    ry: float
    angle: float
    fill: float
    rim: float
    background: float
    key_angle: float = 0.
    rim_angle: float = 0.
    key_softness: float = 50.
    rim_softness: float = 50.
    key_temperature: float = 5600.
    key_gel_hue: float = 30.
    key_gel_strength: float = 0.
    rim_temperature: float = 5600.
    rim_gel_hue: float = 210.
    rim_gel_strength: float = 0.

    @classmethod
    def from_data(cls, d):
        if not isinstance(d, dict) or set(d) - cls.__annotations__.keys():
            raise ValueError('Invalid studio light settings.')
        style, side = d.get('style', 'softbox'), d.get('side', 'left')
        if style not in ('softbox', 'split', 'beauty', 'low-key', 'high-key') or side not in ('left','right'):
            raise ValueError('Choose a studio setup and light direction.')
        # Permit the same off-frame centers as ordinary masks after a recrop.
        return cls(style, _number(d,'amount',0,0,150), side,
                   _number(d,'x',.5,-10000,10000), _number(d,'y',.45,-10000,10000),
                   _number(d,'rx',.32,1e-8,10000), _number(d,'ry',.48,1e-8,10000),
                   _number(d,'angle',0,-180,180), _number(d,'fill',50,0,100),
                   _number(d,'rim',15,0,100), _number(d,'background',-.6,-2,2),
                   _number(d,'key_angle',0,-180,180), _number(d,'rim_angle',0,-180,180),
                   _number(d,'key_softness',50,0,100), _number(d,'rim_softness',50,0,100),
                   _number(d,'key_temperature',5600,2000,12000),
                   _number(d,'key_gel_hue',30,0,360), _number(d,'key_gel_strength',0,0,100),
                   _number(d,'rim_temperature',5600,2000,12000),
                   _number(d,'rim_gel_hue',210,0,360), _number(d,'rim_gel_strength',0,0,100))

    def gain(self, rgb, x, y, width, height, infrared, sources=None):
        # Dimensionless geometry, shared by reduced previews and every tile.
        # No learned face/depth map. The ellipse is an approximation of form.
        dx, dy = x - self.x*width, y - self.y*height
        a = radians(self.angle)
        u = (cos(a)*dx + sin(a)*dy) / (self.rx*width)
        v = (cos(a)*dy - sin(a)*dx) / (self.ry*height)
        sign = -1 if self.side == 'left' else 1
        r2 = u*u + v*v
        subject = _smooth((1.34 - r2) / 1.08)
        # Soft front, grazing side, overhead, narrow side or wraparound key.
        lateral, elevation, spread, dark, bright = {
            'softbox': (.82, .46, 1.1, -.55, .90),
            'split': (1., .07, .32, -1.35, 1.02),
            'beauty': (.14, .65, 1.05, -.25, .80),
            'low-key': (.92, .48, .55, -1.48, .75),
            'high-key': (.50, .29, 1.45, -.12, 1.0),
        }[self.style]
        # Rotate the lighting gradient in image pixels, independent of the
        # subject ellipse. Keep the gradient's strength in normalized subject
        # coordinates so a narrow oval does not magnify contrast at 90 degrees.
        def direction(h, k, rotation):
            if not rotation:
                return h, k
            phi = radians(rotation)
            rx, ry = self.rx*width, self.ry*height
            c, s = cos(phi), sin(phi)
            a, b = c*h - s*k*rx/ry, s*h*ry/rx + c*k
            scale = hypot(h, k)/hypot(a, b)
            return a*scale, b*scale

        # Approximate the wider penumbra from a larger apparent source.
        # Interpolate widths logarithmically for useful control over small
        # lights. Fifty is the original style response, not a common width.
        def source_width(value, hard, preset, soft):
            if value == 50:
                return preset
            if value < 50:
                return hard * (preset/hard)**(value/50.)
            return preset * (soft/preset)**((value-50.)/50.)

        h, k = direction(sign*lateral, -elevation, self.key_angle)
        spread = source_width(self.key_softness, .075, spread, 3.0)
        key = _smooth(.5 + (h*u + k*v)/spread)
        # Shadow-side fill in linear light. A broad edge lift on the opposite
        # side favors existing midtones so a dark backdrop stays clean.
        fill = self.fill / 100.
        floor = (1. - fill) * (2.**dark) + fill * 1.36
        base = floor + key * (2.**bright - floor)
        stops = np.log2(base)
        gray = _luminance(rgb, (.38, .32, .30) if infrared else LUMA)
        np.maximum(gray, 0., out=gray)
        if self.rim:
            h, k = direction(-sign, -.25, self.rim_angle)
            # A harder rim stays close to the edge and has a sharper cutoff
            # along its direction; a broad source spills farther inward.
            width = source_width(self.rim_softness, .085, .34, .85)
            transition = source_width(self.rim_softness, .25, 1., 2.5)
            if self.rim_softness == 50:
                # Keep old recipes bit-identical, including arithmetic order.
                directional = _smooth(.38 + h*u + k*v)
            else:
                directional = _smooth(.5 + ((h*u + k*v)-.12)/transition)
            edge = np.exp(-((r2 - .68)/width)**2) * directional
            rim_stops = (self.rim/100.) * 1.8 * edge * (gray / (gray + .045))
            stops += rim_stops
        delta = self.background + subject * (stops - self.background)
        rolloff = gray/(gray + .82)
        delta -= np.maximum(delta, 0.) * rolloff
        delta *= self.amount / 100.
        key_color = self.key_temperature != 5600 or self.key_gel_strength
        rim_color = self.rim and (self.rim_temperature != 5600 or self.rim_gel_strength)
        if sources is not None and (key_color or rim_color):
            # Decompose the preset's original exposure into neutral fill,
            # key and rim shares. The same feather, intensity and highlight
            # protection govern the color. Neutral lights still dilute a gel.
            power = subject * (self.amount / 100.) * (1. - rolloff)
            base_share = np.exp2(-rim_stops * power) if self.rim else 1.
            if key_color:
                share = base_share * (1. - np.power(floor / base, power))
                sources.append((share, _source_color(self.key_temperature, self.key_gel_hue,
                                                     self.key_gel_strength, infrared)))
            if rim_color:
                sources.append((1. - base_share, _source_color(self.rim_temperature,
                                self.rim_gel_hue, self.rim_gel_strength, infrared)))
        return np.exp2(delta, out=delta)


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
    masks: tuple[Mask, ...] = ()
    studio: Studio | None = None
    brush: tuple = ()

    @classmethod
    def from_data(cls, data):
        enabled = data.get('subject_enabled', False)
        if type(enabled) is not bool:
            raise ValueError('Subject exposure must be on or off.')
        masks = data.get('masks', [])
        if not isinstance(masks, list) or len(masks) > 8:
            raise ValueError('Use up to eight masks per photo.')
        studio = Studio.from_data(data.get('studio', {}))
        brush = ()
        if data.get('brush', []) != []:
            from brush import parse_brush
            brush = parse_brush(data['brush'])
        light = cls(
            brush=brush,
            studio=studio if studio.amount else None,
            vignette=_number(data, 'vignette', 0, -2, 3),
            subject_enabled=enabled,
            subject_x=_number(data, 'subject_x', .5, 0, 1),
            subject_y=_number(data, 'subject_y', .5, 0, 1),
            radius_x=_number(data, 'radius_x', .25, .03, 1),
            radius_y=_number(data, 'radius_y', .35, .03, 1),
            feather=_number(data, 'feather', 65, 0, 100),
            subject_ev=_number(data, 'subject_ev', 0, -2, 2),
            background_ev=_number(data, 'background_ev', 0, -2, 2),
            masks=tuple(Mask.from_data(mask) for mask in masks))
        if masks or brush or light.studio or light.vignette or enabled and (light.subject_ev or light.background_ev):
            return light
        return None

    def padding(self, width, height):
        """Two pixels of prefilter support plus two guided-filter windows."""
        if any(m.enabled and m.clarity for m in self.masks):
            return 2 + 2 * detail_radii(max(width, height))[1]
        return 0

    def _subject_gain(self, x, y, width, height):
        if self.subject_ev == self.background_ev:
            return np.float32(2. ** self.subject_ev)
        t = _ellipse(x - self.subject_x * width, y - self.subject_y * height,
                     self.radius_x * width, self.radius_y * height, 0, self.feather)
        # Interpolate in stops so the midpoint is the mean exposure in EV.
        t *= self.subject_ev - self.background_ev
        t += self.background_ev
        return np.exp2(t, out=t)

    def _mask_gain(self, rgb, x, y, width, height, infrared, proof, ir_color):
        # All masks read one exposure. A lift in one mask must never shift
        # another mask's luminance limits or feed an edge into its clarity.
        gray = light = stops = detail = None
        delta = None
        fields = {}
        for index, mask in enumerate(self.masks):
            show = proof is not None and proof[0] == index
            if not (show or mask.active):
                continue
            area = mask.shape(x, y, width, height)
            limited = mask.low > 0 or mask.high < 100
            tonal = mask.contrast or mask.shadows or mask.highlights
            if gray is None and (limited or tonal):
                gray = _luminance(rgb, (.38, .32, .30) if infrared else LUMA)
                np.maximum(gray, 0., out=gray)
            gate = 1.
            if limited:
                if light is None:
                    # sRGB-encoded scene luminance, measured before development.
                    light = 100. * np.where(gray <= .0031308, gray * 12.92, 1.055 * gray**(1/2.4) - .055)
                    np.minimum(light, 100., out=light)
                gate = mask.tonal_range(light)
                area *= gate
            if show:
                proof[1](int(x[0, 0]), int(y[0, 0]), area)
            if not mask.active:
                continue
            if tonal or mask.ev or mask.outside or mask.clarity:
                if delta is None:
                    delta = np.zeros_like(area)
                if mask.outside:
                    delta += mask.outside * gate
                change = mask.ev - mask.outside
                if tonal:
                    if stops is None:
                        stops = np.log2(np.maximum(gray, 1e-7) / .18)
                    if mask.contrast:
                        change += (.0032 * mask.contrast) * np.clip(stops, -4., 4.)
                    if mask.shadows:
                        change += (.015 * mask.shadows) * _smooth(-stops / 4.)
                    if mask.highlights:
                        change += (.0125 * mask.highlights) * _smooth(stops / 3.25)
                if mask.clarity:
                    if detail is None:
                        detail = detail_signal(rgb, detail_radii(max(width, height)), 1., 0, 100)
                    change += (.06 * mask.clarity) * detail
                delta += area * change
            for key in ('warmth', 'tint', 'saturation'):
                value = getattr(mask, key)
                if value:
                    fields[key] = fields.get(key, 0.) + (value / 100.) * area
        if fields:
            if infrared:
                # Keep local color away from calibrated IR signal ratios.
                if ir_color is not None:
                    ir_color.update(fields)
            else:
                _color(rgb, fields, LUMA)
        if delta is None:
            return np.float32(1.)
        np.clip(delta, -8., 8., out=delta)
        return np.exp2(delta, out=delta)

    @staticmethod
    def finish_ir(scan, ir_color, mono=False):
        """Apply deferred local color in linear sRGB after IR reconstruction."""
        _color(scan, ir_color, SRGB_LUMA)
        if 'studio' in ir_color:
            sources = ir_color['studio']
            if mono:
                sources = [(share, (SRGB_LUMA @ change,) * 3) for share, change in sources]
            _illuminate(scan, sources)
        return scan

    def apply(self, rgb, x0, y0, width, height, *, infrared=False, proof=None,
              ir_color=None, custom_gain=None):
        """Scale a linear RGB band in place. Return gain for the IR noise floor."""
        h, w = rgb.shape[:2]
        # Global pixel centers keep previews, padded bands and detail crops aligned.
        x = np.arange(x0, x0 + w, dtype='f')[None, :] + .5
        y = np.arange(y0, y0 + h, dtype='f')[:, None] + .5
        gain = np.float32(1.)
        if custom_gain is not None:
            gain = np.asarray(custom_gain, dtype='f')
        elif self.vignette:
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
            gain = gain * subject
        if self.brush:
            from brush import brush_gain
            brush_proof = (-1 - proof[0], proof[1]) if proof and proof[0] < 0 else None
            gain = gain * brush_gain(self.brush, rgb, x0, y0, width, height, infrared, brush_proof)
        sources = []
        if self.studio:
            gain = gain * self.studio.gain(rgb, x, y, width, height, infrared, sources)
        if self.masks:
            gain = gain * self._mask_gain(rgb, x, y, width, height, infrared, proof, ir_color)
        if sources:
            if not infrared:
                _illuminate(rgb, sources)
            elif ir_color is not None:
                ir_color['studio'] = sources
        rgb *= gain[..., None]
        return gain
