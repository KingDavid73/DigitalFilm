"""Destination sharpening works in encoded output units at the final pixel size."""
import unittest
from unittest.mock import patch

import numpy as np

from output_finish import _recipe, finish


class OutputFinishTests(unittest.TestCase):
    def test_master_or_off_is_unmodified(self):
        rgb = np.random.default_rng(4).integers(0, 256, (45, 80, 3), dtype=np.uint8)
        original = rgb.copy()
        for intent, amount in [('master', 3), ('phone', 0), ('matte', 0)]:
            self.assertIs(finish(rgb, intent, amount, 24, 36, 6000), rgb)
            np.testing.assert_array_equal(rgb, original)

    def test_threshold_and_halo_control(self):
        for dtype, unit in [(np.uint8, 1), (np.uint16, 257)]:
            rgb = np.full((5, 128, 3), 50*unit, dtype=dtype)
            rgb[:, 10] += unit
            rgb[:, 64:] = 125*unit
            rgb[:, 100:] = 255*unit
            original = rgb.copy()
            out = finish(rgb, 'matte', 3, 24, 36, 6000)
            self.assertIs(out, rgb)
            self.assertEqual(out.dtype, dtype)
            np.testing.assert_array_equal(out[:, :30], original[:, :30])
            np.testing.assert_array_equal(out[:, 100:], original[:, 100:])
            difference = out.astype('i') - original
            self.assertLess(difference[1, 63, 0], 0)
            self.assertGreater(difference[1, 64, 0], 0)
            self.assertLessEqual(np.abs(difference).max(), 9*unit)

    def test_increasing_strength_preserves_channel_differences(self):
        rgb = np.full((32, 64, 3), [42, 105, 135], dtype='uint8')
        rgb[:, 32:] += 34
        for intent in ('phone', 'monitor', 'glossy', 'matte'):
            previous = 0
            for amount in (1, 2, 3):
                out = finish(rgb.copy(), intent, amount, 24, 36, 6000)
                difference = out.astype('i') - rgb
                np.testing.assert_array_equal(difference[..., 0], difference[..., 1])
                np.testing.assert_array_equal(difference[..., 0], difference[..., 2])
                contrast = np.abs(difference).sum()
                self.assertGreater(contrast, previous)
                previous = contrast

    def test_grain_and_checkerboard_gain_is_limited(self):
        rng = np.random.default_rng(77)
        grain = np.rint(rng.normal(120, 3, (140, 180, 1))).astype('uint8')
        sky = np.repeat(grain, 3, axis=2)
        output = finish(sky.copy(), 'phone', 2, 24, 36, 1200)
        self.assertLess(output.std(), 1.08 * sky.std())
        checker = (np.indices((100, 120)).sum(axis=0) % 2) * 48
        grid = np.repeat((95 + checker[..., None]).astype('uint8'), 3, axis=2)
        output = finish(grid.copy(), 'monitor', 3, 24, 36, 1200)
        np.testing.assert_array_equal(output[1:-1, 1:-1], grid[1:-1, 1:-1])

    def test_print_radius_tracks_viewing_angle_with_limits(self):
        def radius(intent='glossy', inches=24, distance=36, pixels=6000):
            return _recipe(intent, inches, distance, pixels)[0]
        self.assertLess(radius(), radius('matte'))
        self.assertLess(radius(), radius(distance=60))
        self.assertLess(radius(), radius(inches=12))
        self.assertLess(radius(), radius(pixels=10000))
        self.assertEqual(radius(), radius(inches=48, distance=72))
        self.assertLessEqual(radius('matte', 4, 200, 12000), 3.2)
        self.assertEqual(radius('monitor'), radius('monitor', 4, 200, 12000))

    def test_overlapping_bands_match_full_and_padded_crop(self):
        rng = np.random.default_rng(3)
        for dtype in (np.uint8, np.uint16):
            rgb = rng.integers(0, np.iinfo(dtype).max, (522, 197, 3), dtype=dtype)
            args = ('matte', 2, 4, 200, 8200)
            strips = finish(rgb.copy(), *args)
            with patch('output_finish._BAND', len(rgb)):
                full = finish(rgb.copy(), *args)
            np.testing.assert_array_equal(strips, full)
            crop = finish(rgb[70:430, 20:180].copy(), *args)
            np.testing.assert_array_equal(crop[10:-10, 10:-10], strips[80:420, 30:170])
