"""Layered Dodge & Burn, evaluated in stops on the common scene exposure."""
from dataclasses import dataclass
import math

import numpy as np

from corrections import LUMA


@dataclass(frozen=True)
class Stroke:
    points: tuple
    r: float
    feather: float
    flow: float
    erase: bool


@dataclass(frozen=True)
class Layer:
    name: str
    enabled: bool
    ev: float
    range: str
    strokes: tuple


def _number(value, lo, hi):
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f'Brush value must be between {lo} and {hi}.')
    return float(value)


def parse_brush(data):
    if not isinstance(data, (list, tuple)) or len(data) > 12:
        raise ValueError('Use up to 12 Dodge & Burn layers.')
    result = []
    points_left, strokes_left = 6000, 300
    for layer in data:
        if not isinstance(layer, dict) or layer.keys() - Layer.__annotations__.keys():
            raise ValueError('Invalid Dodge & Burn layer.')
        ev = _number(layer.get('ev', .35), -2, 2)
        name = layer.get('name', 'Dodge' if ev >= 0 else 'Burn')
        enabled, tones = layer.get('enabled', True), layer.get('range', 'all')
        if (not isinstance(name, str) or not 1 <= len(name) <= 40 or not name.isprintable()
                or name != name.strip()):
            raise ValueError('Enter a single-line layer name up to 40 characters.')
        if type(enabled) is not bool or tones not in ('all', 'shadows', 'midtones', 'highlights'):
            raise ValueError('Invalid Dodge & Burn switch or tone range.')
        paths = layer.get('strokes', [])
        if not isinstance(paths, (tuple, list)) or len(paths) > strokes_left:
            raise ValueError('Use up to 300 strokes per photo.')
        strokes_left -= len(paths)
        strokes = []
        for path in paths:
            if not isinstance(path, dict) or path.keys() - Stroke.__annotations__.keys():
                raise ValueError('Invalid brush stroke.')
            erase, points = path.get('erase', False), path.get('points')
            if type(erase) is not bool:
                raise ValueError('The eraser must be on or off.')
            if not isinstance(points, (list, tuple)) or not 1 <= len(points) <= points_left:
                raise ValueError('Each stroke needs a point. Use up to 6,000 points per photo.')
            points_left -= len(points)
            # Recropping can move both the path and brush edge outside the frame.
            coords = []
            for pair in points:
                if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                    raise ValueError('Expected two brush coordinates.')
                p = tuple(_number(v, -10000, 10000) for v in pair)
                if not coords or coords[-1] != p:
                    coords.append(p)
            strokes.append(Stroke(tuple(coords), _number(path.get('r', .05), 1e-8, 10000),
                                  _number(path.get('feather', 75), 0, 100),
                                  _number(path.get('flow', 100), 1, 100), erase))
        result.append(Layer(name, enabled, ev, tones, tuple(strokes)))
    return tuple(result)


def _smooth(x):
    np.clip(x, 0., 1., out=x)
    x *= x * (3. - 2.*x)
    return x


def _paint(mask, stroke, x0, y0, width, height):
    """Sweep one disk along a polyline. Nearest distance gives the maximum
    brush weight, independent of pointer sampling rate and self-intersections.
    """
    h, w = mask.shape
    radius = stroke.r * min(width, height)
    feather = radius * (stroke.feather / 100.)
    edge = max(1., feather)
    outer = radius + .5 * (edge - feather)
    # Use global pixel centers even inside padded render bands and 1:1 crops.
    points = np.asarray(stroke.points) * [width, height]
    a, b = (points[:-1], points[1:]) if len(points) > 1 else (points, points)
    step = max(1, int(edge / 64))
    bound = outer + (step if step > 1 else 0)
    lo, hi = np.minimum(a, b) - bound, np.maximum(a, b) + bound
    active = (lo[:, 0] < x0+w) & (lo[:, 1] < y0+h) & (hi[:, 0] > x0) & (hi[:, 1] > y0)
    if not active.any():
        return
    lo = np.maximum([x0, y0], np.floor(lo[active])).astype(int)
    hi = np.minimum([x0+w, y0+h], np.ceil(hi[active])).astype(int)
    left, top = lo.min(axis=0)
    right, bottom = hi.max(axis=0)
    # Large soft brushes need only a smooth coverage field. Evaluate at
    # least 64 samples across the falloff and interpolate on a globally
    # anchored lattice so overlapping bands use exactly the same weights.
    if step > 1:
        lo //= step
        hi = (hi-1)//step + 2
    gx, gy = lo.min(axis=0)
    end_x, end_y = hi.max(axis=0)
    coverage = np.full((end_y-gy, end_x-gx), outer**2, dtype='f')
    xs = np.arange(gx, end_x, dtype=float)*step + .5
    ys = np.arange(gy, end_y, dtype=float)[:, None]*step + .5
    for (ax, ay), (bx, by), (l, t), (r, btm) in zip(a[active], b[active], lo, hi):
        ix, iy = slice(l-gx, r-gx), slice(t-gy, btm-gy)
        # Only the clipped support of the segment is rasterized. A single
        # point turns into a dab, and fast pointer movements leave no gaps.
        target = coverage[iy, ix]
        dx, dy = bx-ax, by-ay
        # Double precision through the projection avoids cancellation on
        # strokes whose endpoints are well outside a later crop.
        u, v = xs[ix] - ax, ys[iy] - ay
        if dx or dy:
            length = math.hypot(dx, dy)
            ux, uy = float(dx/length), float(dy/length)
            along = np.clip(ux*u + uy*v, 0., length)
            u = u - along*ux
            v = v - along*uy
        np.minimum(target, u*u + v*v, out=target)
    np.sqrt(coverage, out=coverage)
    np.subtract(outer, coverage, out=coverage)
    coverage /= edge
    _smooth(coverage)
    if step > 1:
        ix, fx = np.divmod(np.arange(left, right), step)
        iy, fy = np.divmod(np.arange(top, bottom), step)
        ix -= gx
        iy -= gy
        fx, fy = fx.astype('f') / step, fy.astype('f')[:, None] / step
        rows = coverage[:, ix] * (1.-fx) + coverage[:, ix+1] * fx
        coverage = rows[iy] * (1.-fy) + rows[iy+1] * fy
    coverage *= stroke.flow / 100
    area = mask[top-y0:bottom-y0, left-x0:right-x0]
    if stroke.erase:
        area *= 1. - coverage
    else:
        area += (1. - area)*coverage


def brush_gain(layers, rgb, x0, y0, width, height, infrared=False, proof=None):
    """Return one color-neutral gain field shared by RGB and IR channels."""
    delta = np.zeros(rgb.shape[:2], dtype='f')
    stops = None
    for index, layer in enumerate(layers):
        show = proof is not None and proof[0] == index
        if not show and (not layer.enabled or not layer.ev or not layer.strokes):
            continue
        mask = np.zeros_like(delta)
        for stroke in layer.strokes:
            _paint(mask, stroke, x0, y0, width, height)
        if layer.range != 'all':
            if stops is None:
                # All tone gates read the same light. Brightening a ridge in
                # one layer must not change how the next selects the snow.
                weights = np.array([.38, .32, .30], dtype='f') if infrared else LUMA
                red, green, blue = np.moveaxis(rgb, -1, 0)
                light = green + weights[0]*(red-green) + weights[2]*(blue-green)
                stops = np.log2(np.maximum(light, 1e-7) / .18)
            # Three-stop transitions centered on middle gray. Even at two
            # stops per layer the curve remains monotone across the gate.
            if layer.range == 'shadows':
                mask *= _smooth(stops / -3.)
            elif layer.range == 'highlights':
                mask *= _smooth(stops / 3.)
            else:
                mask *= 1. - _smooth(np.abs(stops) / 3.)
        if show:
            proof[1](x0, y0, mask)
        if layer.enabled and layer.ev:
            delta += layer.ev * mask
    np.clip(delta, -8., 8., out=delta)
    return np.exp2(delta, out=delta)
