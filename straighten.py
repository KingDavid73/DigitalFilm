"""Crop and rotate the original linear camera image in one pass."""
from concurrent.futures import ThreadPoolExecutor
from math import ceil, cos, floor, isfinite, radians, sin
from typing import NamedTuple

import numpy as np
from PIL import Image


class Crop(NamedTuple):
    """Fractions of the straightened image, excluding any export margins."""
    x: float
    y: float
    w: float
    h: float
    ratio: str = 'free'


RATIOS = ('free', 'original', '1:1', '3:4', '4:3', '4:5', '5:4',
          '2:3', '3:2', '9:16', '16:9')


def parse_crop(data):
    if data is None:
        return None
    if not isinstance(data, dict) or data.get('ratio', 'free') not in RATIOS:
        raise ValueError('Choose a valid crop ratio.')
    values = [data.get(k) for k in ('x', 'y', 'w', 'h')]
    if any(type(v) not in (float, int) or not 0 <= v <= 1 or not isfinite(v)
           for v in values):
        raise ValueError('Invalid crop rectangle.')
    x, y, w, h = values
    if not w or not h or x + w > 1.000000001 or y + h > 1.000000001:
        raise ValueError('Keep the crop inside the photograph.')
    return Crop(x, y, w, h, data.get('ratio', 'free'))


def crop_size(width, height, angle):
    """Largest centered crop retaining the original proportions, rounded inward."""
    if angle == 0:
        return width, height
    a = radians(angle)
    # Inverse-rotate the output rectangle. Both projected extents must fit.
    scale = abs(cos(a)) + max(width / height, height / width) * abs(sin(a))
    return max(1, floor(width / scale)), max(1, floor(height / scale))


def crop_box(width, height, angle, crop):
    """Resolve the selection in safe-canvas pixels. Mirrors pixelBox in straighten.js."""
    sw, sh = crop_size(width, height, angle)
    if crop is None:
        return 0, 0, sw, sh
    # Round as JavaScript does. On another frame the aspect may differ.
    # Center the largest locked crop inside the copied rectangle in that case.
    w = min(sw, max(1, floor(crop.w * sw + .5)))
    h = min(sh, max(1, floor(crop.h * sh + .5)))
    if crop.ratio == 'original':
        w, h = max(1, min(w, floor(h * sw / sh + .5))), max(1, min(h, floor(w * sh / sw + .5)))
    elif crop.ratio != 'free':
        p, q = map(int, crop.ratio.split(':'))
        k = min(w // p, h // q)
        if k < 1:
            raise ValueError('The photograph is too small for this crop ratio.')
        w, h = k * p, k * q
    x = floor((crop.x + .5 * crop.w) * sw - .5 * w + .5)
    y = floor((crop.y + .5 * crop.h) * sh - .5 * h + .5)
    return max(0, min(sw - w, x)), max(0, min(sh - h, y)), w, h


def rotate(pixels, angle, crop=None):
    """Select from a uint16 linear image, positive angles clockwise."""
    if angle == 0 and crop is None:
        return pixels
    height, width, channels = pixels.shape
    if channels != 3 or pixels.dtype != np.uint16:
        raise ValueError('Straightening requires linear 16-bit RGB pixels.')
    sw, sh = crop_size(width, height, angle)
    ox, oy, w, h = crop_box(width, height, angle, crop)
    if angle == 0:
        return pixels[oy:oy+h, ox:ox+w]
    output = np.empty((h, w, 3), dtype=np.uint16)
    c, s = cos(radians(angle)), sin(radians(angle))
    tile = 1024

    def draw(origin):
        x, y = origin
        tw, th = min(tile, w - x), min(tile, h - y)
        # Pillow maps output pixel centers back into the source. Keep all
        # tiles on one grid and include the full bicubic kernel at each seam.
        u = c * (x + ox - sw / 2) + s * (y + oy - sh / 2) + width / 2
        v = -s * (x + ox - sw / 2) + c * (y + oy - sh / 2) + height / 2
        left = max(0, floor(u + min(0, s * th)) - 2)
        right = min(width, ceil(u + c * tw + max(0, s * th)) + 2)
        top = max(0, floor(v + min(0, -s * tw)) - 2)
        bottom = min(height, ceil(v + c * th + max(0, -s * tw)) + 2)
        inverse = (c, s, u - left, -s, c, v - top)
        for channel in range(3):
            plane = pixels[top:bottom, left:right, channel].astype('f', order='C')
            image = Image.fromarray(plane).transform(
                (tw, th), Image.Transform.AFFINE, inverse, Image.Resampling.BICUBIC)
            values = np.array(image)
            np.clip(values, 0, 65535, out=values)
            output[y:y+th, x:x+tw, channel] = np.rint(values, out=values)

    # Bound scratch memory independently of the sensor resolution.
    if w <= tile and h <= tile:
        draw((0, 0))
    else:
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(draw, ((x, y) for y in range(0, h, tile) for x in range(0, w, tile))))
    return output
