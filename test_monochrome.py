"""Panchromatic filter, print and native render checks."""
from dataclasses import replace
import unittest

import numpy as np

from corrections import SRGB_LUMA
from imaging import Frame, SRGB_TO_2020
from monochrome import FILTERS, MONO_STOCKS, filter_records, tone_print
from portra import Adjustments
from stocks import STOCKS


class MonochromeTests(unittest.TestCase):
    def test_filter_separation(self):
        # Blue sky, warm skin and foliage expressed in linear sRGB.
        chart = np.array([[[.065, .25, .73], [.34, .12, .085], [.07, .27, .04]]],
                         dtype='f') @ SRGB_TO_2020.T
        for name in MONO_STOCKS:
            stock = STOCKS[name]
            base = chart @ stock.sensitivity.T
            patches = {}
            for color in FILTERS:
                s = Adjustments(stock=name, mono_filter=color)
                result = filter_records(base, chart, s, stock)
                self.assertEqual(result.dtype, np.float32)
                patches[color] = result[0, :, 0]
            sky, skin, leaves = np.array([patches[k] for k in
                                          ('blue', 'none', 'yellow', 'orange', 'red')]).T
            self.assertTrue(np.all(np.diff(sky) < 0))
            self.assertTrue(np.all(np.diff(skin) > 0))
            self.assertGreater(patches['green'][2], leaves.max())
            self.assertGreater(patches['green'][2], patches['green'][1])

    def test_compensation_and_optical_density(self):
        gray = np.linspace(0., 2., 128, dtype='f')[:, None] * np.ones(3, 'f')
        primaries = np.eye(3, dtype='f')
        for name in MONO_STOCKS:
            stock = STOCKS[name]
            base = gray @ stock.sensitivity.T
            bare = primaries @ stock.sensitivity.T
            for color in FILTERS[1:]:
                s = Adjustments(stock=name, mono_filter=color)
                for strength in (1, 50, 100):
                    out = filter_records(base, gray, replace(s, filter_strength=strength), stock)
                    np.testing.assert_allclose(out, base, rtol=3e-7)
                s = replace(s, filter_compensate=False)
                half = filter_records(bare, primaries, replace(s, filter_strength=50), stock)
                full = filter_records(bare, primaries, s, stock)
                self.assertTrue(np.all((0 < full) & (full < half) & (half < bare)))
                np.testing.assert_allclose(half * half, bare * full, rtol=3e-7)

    def test_print_tones(self):
        ramp = np.linspace(0., 1., 10001, dtype='f')[:, None] * np.ones(3, 'f')
        for tone in ('warm', 'selenium'):
            s = Adjustments(stock='hp5plus', print_tone=tone, tone_amount=100)
            result = tone_print(ramp, s)
            self.assertEqual(result.dtype, np.float32)
            self.assertTrue(np.all(np.diff(result, axis=0) > 0.))
            np.testing.assert_allclose(result @ SRGB_LUMA, ramp[:, 0], atol=2e-7)
            np.testing.assert_array_equal(result[[0, -1]], ramp[[0, -1]])
            r, g, b = result[1800]
            if tone == 'warm':
                self.assertTrue(r > g > b)
            else:
                self.assertTrue(b > r > g)
                self.assertGreater(np.ptp(result[1800]), 10 * np.ptp(result[8000]))
            for half in (replace(s, strength=.5), replace(s, tone_amount=50)):
                np.testing.assert_allclose(tone_print(ramp, half), (ramp + result) / 2., atol=1e-7)
            np.testing.assert_array_equal(tone_print(ramp, replace(s, strength=3.)), result)

    def test_bypass_and_partial_color(self):
        rgb = np.array([[.4, .32, .14], [0., .7, 1.], [-.2, .1, .5], [1.2, .6, .8]], 'f')
        active = Adjustments(stock='trix400', mono_filter='red', print_tone='warm')
        for key, stock in STOCKS.items():
            s = replace(active, stock=key)
            records = rgb @ stock.sensitivity.T
            disabled = [s] if key not in MONO_STOCKS else [
                replace(s, strength=0.), replace(s, filter_strength=0, tone_amount=0),
                Adjustments(stock=key)]
            for setting in disabled:
                self.assertIs(filter_records(records, rgb, setting, stock), records)
                self.assertIs(tone_print(rgb, setting), rgb)
        tinted = tone_print(rgb, replace(active, strength=.5))
        np.testing.assert_array_equal(tinted[1:], rgb[1:])
        np.testing.assert_allclose(tinted @ SRGB_LUMA, rgb @ SRGB_LUMA, atol=1e-7)

    def test_render_and_native_crop(self):
        pixels = np.random.default_rng(51).integers(100, 48000, (1200, 160, 3), dtype='uint16')
        frame = Frame(pixels, 1., 'test', 400, 18, 0.)
        s = Adjustments(stock='trix400', mono_filter='orange', print_tone='warm',
                        emulsion='auto', scan_enabled=True)
        full = frame.photo(s, tiff=True)
        np.testing.assert_array_equal(full, frame.photo(replace(s, emulsion='full'), tiff=True))
        crop = frame.photo(s, tiff=True, preview=True, detail=(.5, 1024/1200, 100, 96))
        np.testing.assert_allclose(crop, full[976:1072, 30:130], atol=1, rtol=0)
        self.assertGreater(full[..., 0].mean(), full[..., 2].mean())
        neutral = replace(s, print_tone='neutral')
        plain = replace(neutral, mono_filter='none')
        self.assertFalse(np.array_equal(frame.photo(neutral), frame.photo(plain)))
        np.testing.assert_array_equal(frame.photo(s, before=True), frame.photo(plain, before=True))


if __name__ == '__main__':
    unittest.main()
