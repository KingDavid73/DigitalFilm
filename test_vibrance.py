"""Output color checks on linear sRGB patches."""
import unittest

import numpy as np

from corrections import SRGB_LUMA, saturate, vibrance


class TestVibrance(unittest.TestCase):
    def test_exact_bypass_and_neutrals(self):
        rgb = np.random.default_rng(12).random((50, 61, 3), dtype='f')
        self.assertIs(vibrance(rgb, 0), rgb)
        neutral = np.repeat(np.linspace(-.2, 1.5, 512, dtype='f')[:, None], 3, axis=1)
        for amount in (-100, -1, 1, 100):
            np.testing.assert_array_equal(vibrance(neutral, amount), neutral)

    def test_muted_colors_and_warm_hues(self):
        muted, vivid, warm, cool = patches = np.array([
            [.32, .38, .45], [.05, .30, .70],
            [.40, .20, .10], [.10, .20, .40],
        ], dtype='f')
        result = vibrance(patches, 100)
        gain = np.ptp(result, axis=-1) / np.ptp(patches, axis=-1) - 1.
        self.assertGreater(gain[0], 2 * gain[1])
        self.assertGreater(gain[2], 0.)
        self.assertLess(gain[2], .8 * gain[3])
        self.assertGreater(np.ptp(result[0]) - np.ptp(muted),
                           np.ptp(result[1]) - np.ptp(vivid))

    def test_negative_retains_strong_colors(self):
        patches = np.array([[[.3, .4, .35], [1., 0., 0.]]], dtype='f')
        out = vibrance(patches, -100)
        self.assertLess(np.ptp(out[0, 0]), .01)
        self.assertAlmostEqual(np.ptp(out[0, 1]), .5)
        self.assertEqual(np.max(np.ptp(saturate(out, -100), axis=-1)), 0.)

    def test_luminance_hue_and_monotonic_response(self):
        rgb = np.random.default_rng(7).random((90, 111, 3), dtype='f')
        source = rgb.copy()
        y = rgb @ SRGB_LUMA
        original = np.ptp(rgb, axis=-1)
        previous = 0.
        for amount in (-100, -40, 0, 10, 50, 100):
            out = vibrance(rgb, amount)
            self.assertEqual(out.dtype, rgb.dtype)
            self.assertGreaterEqual(out.min(), 0.)
            self.assertLessEqual(out.max(), 1.)
            np.testing.assert_allclose(out @ SRGB_LUMA, y, atol=2e-7)
            spread = np.ptp(out, axis=-1)
            self.assertTrue(np.all(spread >= previous - 2e-7))
            previous = spread
            # The output stays on the same ray from equal-luma gray.
            expected = y[..., None] + (rgb - y[..., None]) * (spread / original)[..., None]
            np.testing.assert_allclose(out, expected, atol=3e-7)
        np.testing.assert_array_equal(rgb, source)

    def test_headroom_and_boundaries(self):
        patches = np.array([[[1.3, .8, .5], [-.1, .5, .2], [0., .3, .9],
                             [1., .7, 0.], [0., 0., 0.], [1., 1., 1.]]], dtype='f')
        with np.errstate(divide='raise', invalid='raise'):
            for adjust in (vibrance, saturate):
                np.testing.assert_array_equal(adjust(patches, 100), patches)


if __name__ == '__main__':
    unittest.main()
