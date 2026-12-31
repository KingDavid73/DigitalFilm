"""Geometry, interpolation and linear precision checks for straightening."""
from math import cos, radians, sin
import unittest

import numpy as np
from PIL import Image

from straighten import crop_size, rotate


class StraightenTests(unittest.TestCase):
    def test_no_rotation(self):
        pixels = np.zeros((153, 247, 3), dtype=np.uint16)
        self.assertIs(rotate(pixels, 0), pixels)
        self.assertEqual(crop_size(247, 153, 0), (247, 153))

    def test_largest_inscribed_crop(self):
        for width, height in [(8256, 6192), (6192, 8256), (4896, 3264),
                              (1001, 1001), (10000, 511)]:
            for a in (.01, 2.57, 14.9, 15):
                w, h = crop_size(width, height, a)
                self.assertEqual((w, h), crop_size(width, height, -a))
                c, s = cos(radians(a)), sin(radians(a))
                self.assertLessEqual(w * c + h * s, width)
                self.assertLessEqual(w * s + h * c, height)
                self.assertTrue((w+1) * c + (h+1) * s > width or
                                (w+1) * s + (h+1) * c > height)
                self.assertLess(abs(w * height - h * width), max(width, height))

    def test_clockwise_and_counterclockwise(self):
        # A point to the right of center must fall below it for positive angles.
        image = np.zeros((321, 421, 3), np.uint16)
        image[157:164, 307:314, 1] = 65535
        for angle in (-15, -3.2, .7, 13.99):
            out = rotate(image, angle)
            h, w = out.shape[:2]
            y, x = np.nonzero(out[..., 1] >= 32768)
            self.assertAlmostEqual(x.mean() - (w-1)/2, 100 * cos(radians(angle)), delta=.4)
            self.assertAlmostEqual(y.mean() - (h-1)/2, 100 * sin(radians(angle)), delta=.4)
            self.assertFalse(out[..., 0].any() or out[..., 2].any())

    def test_corners_and_precision(self):
        for w, h in [(401, 301), (302, 504), (2048, 81), (1, 75)]:
            pixels = np.full((h, w, 3), [1, 32769, 65534], dtype=np.uint16)
            for a in (-15, -1.13, .01, 14.99):
                result = rotate(pixels, a)
                self.assertEqual(result.dtype, np.uint16)
                self.assertEqual(result.shape[:2][::-1], crop_size(w, h, a))
                self.assertTrue(np.all(result == [1, 32769, 65534]))

    def test_tiles_match_one_float_transform(self):
        # Non-contiguous source, matching a portrait-oriented RAF. Check the
        # entire result against a single pass through Pillow at full precision.
        data = np.random.default_rng(17).integers(0, 65536, (1247, 1409), dtype='uint16')
        pixels = np.rot90(np.repeat(data[..., None], 3, axis=2))
        pixels.setflags(write=False)
        height, width = pixels.shape[:2]
        plane = Image.fromarray(pixels[..., 1].astype('f'))
        for angle in (-8.3, 6.65):
            out = rotate(pixels, angle)
            h, w = out.shape[:2]
            c, s = cos(radians(angle)), sin(radians(angle))
            affine = (c, s, (width - w*c - h*s)/2, -s, c, (height + w*s - h*c)/2)
            expected = plane.transform((w, h), Image.Transform.AFFINE, affine,
                                       Image.Resampling.BICUBIC)
            reference = np.rint(np.clip(np.asarray(expected), 0, 65535))
            self.assertLessEqual(np.max(np.abs(out[..., 1] - reference)), 1)
