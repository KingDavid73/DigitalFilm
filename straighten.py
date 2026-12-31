"""Rotate the linear camera image once, before applying film or output color."""
from concurrent.futures import ThreadPoolExecutor
from math import ceil, cos, floor, radians, sin

import numpy as np
from PIL import Image


def crop_size(width, height, angle):
    """Largest centered crop retaining the original proportions, rounded inward."""
    if angle == 0:
        return width, height
    a = radians(angle)
    # Inverse-rotate the output rectangle. Both projected extents must fit.
    scale = abs(cos(a)) + max(width / height, height / width) * abs(sin(a))
    return max(1, floor(width / scale)), max(1, floor(height / scale))


def rotate(pixels, angle):
    """Straighten uint16 linear RGB by an angle in degrees, positive clockwise."""
    if angle == 0:
        return pixels
    height, width, channels = pixels.shape
    if channels != 3 or pixels.dtype != np.uint16:
        raise ValueError('Straightening requires linear 16-bit RGB pixels.')
    w, h = crop_size(width, height, angle)
    output = np.empty((h, w, 3), dtype=np.uint16)
    c, s = cos(radians(angle)), sin(radians(angle))
    tile = 1024

    def draw(origin):
        x, y = origin
        tw, th = min(tile, w - x), min(tile, h - y)
        # Pillow maps output pixel centers back into the source. Keep all
        # tiles on one grid and include the full bicubic kernel at each seam.
        u = c * (x - w / 2) + s * (y - h / 2) + width / 2
        v = -s * (x - w / 2) + c * (y - h / 2) + height / 2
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
