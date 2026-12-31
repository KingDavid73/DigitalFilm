"""Numerical checks for the independent gradation curve."""
import unittest

import numpy as np

from gradation import grade_tones


class GradationTests(unittest.TestCase):
    def test_neutral_pivot_monotonicity_and_headroom(self):
        y = np.linspace(0., 1., 65536, dtype='f')
        rgb = np.repeat(y[None, :, None], 3, axis=2)
        self.assertIs(rgb, grade_tones(rgb, 0))
        anchors = np.array([-.01, 0., .18, 1., 1.5], dtype='f')[:, None] * np.ones(3, 'f')
        for k in (-100, 48, 100):
            result = grade_tones(rgb, k)
            self.assertEqual(result.dtype, np.float32)
            self.assertTrue(np.all(np.diff(result, axis=1) > 0))
            np.testing.assert_array_equal(result[..., 0], result[..., 1])
            np.testing.assert_array_equal(grade_tones(anchors, k), anchors)

    def test_separation_and_channel_ratios(self):
        # Pairs of values near each region's midpoint, in sqrt lightness.
        pivot = np.sqrt(.18)
        t = np.array([pivot / 2, pivot, (1 + pivot) / 2], 'f')
        pairs = (t[:, None] + np.array([-.005, .005], 'f'))**2
        rgb = np.repeat(pairs[:, :, None], 3, axis=2)
        for k in (-100, 100):
            light = np.sqrt(grade_tones(rgb, k)[..., 0])
            slope = (light[:, 1] - light[:, 0]) * 100
            np.testing.assert_allclose(slope, 1 + k * np.array([.0045, -.0045, .0045]), atol=.001)
            colors = np.array([[.2, .05, .1], [.2, .9, .3], [.93, .1, .1]], 'f')
            out = grade_tones(colors, k)
            self.assertTrue(np.all((out >= 0.) & (out <= 1.)))
            np.testing.assert_allclose(out / out[:, :1], colors / colors[:, :1], rtol=2e-7)
