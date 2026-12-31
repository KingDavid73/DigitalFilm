"""Tests for the print curve in isolation and through the renderer."""
from dataclasses import replace
from itertools import product
import unittest

import numpy as np

from imaging import Frame, encode
from infrared import IRCalibration
from portra import Adjustments
from print_curve import apply_print, preview_curve


def grays(values):
    return np.repeat(np.asarray(values, 'f')[:, None], 3, axis=1)


class PrintCurveTests(unittest.TestCase):
    def test_neutral_bypass_and_graph(self):
        settings = Adjustments()
        rgb = np.random.default_rng(7).uniform(-.2, 1.3, (20, 60, 3)).astype('f')
        self.assertIs(apply_print(rgb, settings), rgb)
        self.assertEqual(preview_curve(settings), '')
        settings = replace(settings, white_point=80, print_contrast=26, print_fade=50)
        points = preview_curve(settings)
        self.assertRegex(points, r'^[0-9]+( [0-9]+){64}$')
        ramp = grays((np.arange(65) / 64.)**2)
        expected = np.sqrt(np.clip(apply_print(ramp, settings)[:, 0], 0., 1.))
        samples = np.array(points.split(), int)
        np.testing.assert_array_equal(samples, np.rint(1000 * expected))
        self.assertEqual((samples[0], samples[-1]), (100, 1000))

    def test_gray_anchor_and_order_at_all_extremes(self):
        pivot = np.float32(.18)
        anchors = [np.nextafter(pivot, np.float32(n)) for n in (0., .18, 1.)]
        ramp = grays(np.sort(np.r_[np.linspace(0., 1., 32769)**2 * 5., anchors]))
        for combo in product(*[(-100, 100)]*5, (0, 100)):
            black, white, toe, mid, shoulder, fade = combo
            settings = Adjustments(black_point=black, white_point=white, print_toe=toe,
                                   print_contrast=mid, print_shoulder=shoulder, print_fade=fade)
            result = apply_print(ramp, settings)
            self.assertEqual(result.dtype, np.float32)
            self.assertTrue(np.all(np.diff(result[:, 0]) >= 0.), combo)
            np.testing.assert_array_equal(result[:, 0], result[:, 1])
            np.testing.assert_array_equal(result[:, 1], result[:, 2])
            np.testing.assert_array_equal(apply_print(grays([.18]), settings), grays([.18]))

    def test_black_cutoff_fade_and_independent_endpoints(self):
        ramp = grays([0., .002, .01, .05, .18, .8, .95, 1., 1.2])
        black = apply_print(ramp, Adjustments(black_point=100))
        np.testing.assert_array_equal(black[:3], 0.)
        self.assertGreater(black[3, 0], 0.)
        matte = apply_print(ramp, Adjustments(black_point=100, print_fade=50))
        np.testing.assert_allclose(matte[:3], .01)
        np.testing.assert_array_equal(matte[4:], ramp[4:])
        self.assertGreater(apply_print(ramp, Adjustments(black_point=-60))[3, 0], .05)
        self.assertGreater(apply_print(ramp, Adjustments(white_point=60))[5, 0], .8)
        self.assertLess(apply_print(ramp, Adjustments(white_point=-60))[7, 0], 1.)
        for sign in (-1, 1):
            toe = apply_print(ramp, Adjustments(print_toe=sign*80))
            shoulder = apply_print(ramp, Adjustments(print_shoulder=sign*80))
            np.testing.assert_array_equal(toe[4:], ramp[4:])
            np.testing.assert_array_equal(shoulder[:5], ramp[:5])
            self.assertLess(sign * (toe[1, 0] - .002), 0.)
            self.assertLess(sign * (shoulder[7, 0] - shoulder[6, 0] - .05), 0.)
        # The shoulder can separate two bright inputs that would both clip.
        bright = grays([1., 1.2])
        shaped = apply_print(bright, Adjustments(print_shoulder=80))
        for tiff in (False, True):
            self.assertEqual(*encode(bright, tiff)[:, 0])
            self.assertLess(*encode(shaped, tiff)[:, 0])

    def test_midtone_slope_and_channel_ratios(self):
        rgb = np.array([[1.34, .31, -.03], [.4, .19, .12], [.12, .035, .022]], 'f')
        rgb.flags.writeable = False
        for amount in (-85, 75):
            settings = Adjustments(print_contrast=amount, print_toe=-40, print_shoulder=40)
            below, above = apply_print(grays([.1795, .1805]), settings)[:, 0]
            self.assertAlmostEqual((above - below) / .001, 2.**(amount/100.), delta=.006)
            out = apply_print(rgb, settings)
            self.assertGreater(out[0, 0], 1.)
            self.assertLess(out[0, 2], 0.)
            np.testing.assert_allclose(out * rgb[:, :1], rgb * out[:, :1], atol=1e-7)
            matte = apply_print(rgb, replace(settings, print_fade=75))
            np.testing.assert_allclose(np.diff(out, axis=1), np.diff(matte, axis=1), atol=1e-7)

    def test_detail_and_full_export(self):
        pixels = np.random.default_rng(31).integers(200, 52000, (1120, 112, 3), dtype='uint16')
        for stock, strength in [('portra400', 0.), ('portra400', 1.), ('ir590aero', 1.)]:
            ir = IRCalibration.estimate(pixels, 'X-E1') if stock == 'ir590aero' else None
            frame = Frame(pixels, 1., 'test', 100, 42, 0., ir=ir)
            base = Adjustments(stock=stock, strength=strength, emulsion='auto')
            settings = replace(base, black_point=18, white_point=12, print_toe=14,
                               print_contrast=38, print_shoulder=25, print_fade=8)
            full = frame.photo(settings, tiff=True)
            np.testing.assert_array_equal(full, frame.photo(replace(settings, emulsion='full'), tiff=True))
            view = dict(tiff=True, preview=True, detail=(.5, 1024/1120, 80, 64))
            crop = frame.photo(settings, **view)
            np.testing.assert_allclose(crop, full[992:1056, 16:96], atol=1, rtol=0)
            self.assertFalse(np.array_equal(crop, frame.photo(base, **view)))


if __name__ == '__main__':
    unittest.main()
