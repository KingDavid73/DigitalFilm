"""Regression checks for scan balance, development, and color edits."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from development import DEVELOPMENT, portra_variant, spectral_records
from imaging import Frame, encode
from portra import Adjustments, render, scan_slopes
from stocks import PORTRA, STOCKS


def simulate(pixels, settings, before=False):
    return render(pixels.copy(), settings, 0., 11., (0, 0), 41, before,
                  (pixels.shape[1], pixels.shape[0]), xe1_ir=STOCKS[settings.stock].infrared)


def gray_patch(stops, settings):
    pixels = np.full((4, 4, 3), .18 * 2. ** stops, dtype='f')
    return encode(simulate(pixels, settings), False)[2, 2]


class ColorTests(unittest.TestCase):
    def test_portra_matches_shared_slope_trial(self):
        s = Adjustments(grain=0, crossover=100)
        np.testing.assert_array_equal(scan_slopes(PORTRA, 100),
                                      np.full(3, .5493378520397718, dtype='f'))
        for stops, expected in [(-2, [59, 56, 49]), (0, [119]*3), (2, [211, 211, 225])]:
            np.testing.assert_array_equal(gray_patch(stops, s), expected)
        np.testing.assert_array_equal(gray_patch(2, replace(s, crossover=0)), [214, 211, 212])

    def test_crossover_every_stock_and_before(self):
        pixels = np.random.default_rng(2).uniform(.001, 1.4, (21, 53, 3)).astype('f')
        for key, stock in STOCKS.items():
            with self.subTest(stock=key):
                s = Adjustments(stock=key, grain=0)
                base = simulate(pixels, s)
                mono = stock.sensitivity.shape[0] == 1
                gains = []
                for percent in (0, 50, 100, 200):
                    alt = replace(s, crossover=percent)
                    slopes = np.asarray(scan_slopes(stock, percent))
                    self.assertTrue(np.all(slopes > 0))
                    gains.append(1. / slopes)
                    if percent == 100:
                        self.assertEqual(np.ptp(slopes), 0)
                    result = simulate(pixels, alt)
                    self.assertTrue(np.all(np.isfinite(result)))
                    if mono or percent == 0:
                        np.testing.assert_array_equal(base, result)
                    else:
                        self.assertGreater(np.max(np.abs(base - result)), .00001)
                np.testing.assert_allclose(gains[1], (gains[0]+gains[2])/2, rtol=2e-6)
                np.testing.assert_allclose(gains[3], 2*gains[2]-gains[0], rtol=2e-6)
                bypass = replace(alt, development='push', spectral=True)
                clean = simulate(pixels, s, before=True)
                np.testing.assert_array_equal(clean, simulate(pixels, bypass, before=True))
                np.testing.assert_array_equal(clean, simulate(pixels, replace(bypass, strength=0)))
                if key != 'portra400':
                    np.testing.assert_array_equal(result, simulate(pixels, bypass))

    def test_slide_pivot_and_extreme_grades(self):
        for key in ('velvia50', 'ektachrome100'):
            s = Adjustments(stock=key, grain=0)
            np.testing.assert_array_equal(gray_patch(0, s),
                                          gray_patch(0, replace(s, crossover=200)))
        for key in STOCKS:
            s = Adjustments(stock=key, grain=1., crossover=200, strength=3.,
                            emulsion='full', film_scale='35mm', interlayer=True)
            rgb = np.linspace(.0001, 8., 240, dtype='f').reshape(8, 10, 3)
            self.assertTrue(np.isfinite(simulate(rgb, s)).all(), key)

    def test_portra_ratings_and_balanced_gray(self):
        original = PORTRA.curves.copy()
        for mode, (ei, _) in DEVELOPMENT.items():
            profile = portra_variant(mode)
            self.assertAlmostEqual(profile.reference, PORTRA.reference-np.log10(ei/400))
            self.assertTrue(np.all(np.diff(profile.curves, axis=0) > 0))
            s = Adjustments(development=mode, grain=0)
            for crossover in (0, 100, 200):
                np.testing.assert_array_equal(gray_patch(0, replace(s, crossover=crossover)), [119]*3)
        for mode, stop, expected in [('push', -2, [51,45,52]), ('pull', 2, [207,202,200]),
                                     ('under', -2, [58,55,57]), ('over', 2, [215,211,213])]:
            np.testing.assert_array_equal(gray_patch(stop, Adjustments(development=mode, grain=0)),
                                          expected)
        np.testing.assert_array_equal(PORTRA.curves, original)

    def test_spectral_mapping(self):
        x = np.random.default_rng(27).random((55, 103, 3), dtype='f')
        gray = np.repeat(np.linspace(0., 8., 200, dtype='f')[None, :, None], 3, axis=2)
        np.testing.assert_allclose(spectral_records(gray), gray, rtol=2e-6)
        y = spectral_records(x)
        self.assertTrue(np.isfinite(y).all() and np.all(y >= 0))
        np.testing.assert_array_equal(2*y, spectral_records(x*2))
        np.testing.assert_array_equal(y[3:19, 20:], spectral_records(x[3:19, 20:]))
        self.assertGreater(np.max(np.abs(y - x @ PORTRA.sensitivity.T)), .01)

    def test_color_workflow_and_exports(self):
        pixels = np.random.default_rng(77).integers(0, 255, (120, 176, 3), dtype='uint8')
        settings = dict(development='push', spectral=True, crossover=100, vibrance=35,
                        emulsion='auto', film_scale='35mm')
        with TemporaryDirectory() as d:
            path = Path(d) / 'swatches.png'
            Image.fromarray(pixels).save(path)
            lib = Library([path], Path(d) / 'scratch')
            data = dict(id=lib.current, **settings)
            s = Adjustments(**settings)
            frame = Frame.open(path)
            self.assertFalse(np.array_equal(frame.photo(s), frame.photo(replace(s, vibrance=0))))
            self.assertFalse(np.array_equal(frame.photo(s, before=True),
                                            frame.photo(replace(s, vibrance=0), before=True)))
            for fmt in ('jpeg', 'tiff'):
                dest = Path(lib.process(dict(data, format=fmt), True)['path'])
                self.assertIn('EI800-Push1-D65-Cross100', dest.name)
                tiff = fmt == 'tiff'
                a = frame.photo(s, tiff=tiff)
                np.testing.assert_array_equal(a, frame.photo(replace(s, emulsion='full'), tiff=tiff))
                if tiff:
                    with tifffile.TiffFile(dest) as f:
                        self.assertIn('vibrance +35%', f.pages[0].description)
                        np.testing.assert_array_equal(f.asarray(), a)
            for kwargs in [dict(strength=0), dict(stock='hp5plus')]:
                name = Path(lib.process({**data, **kwargs}, True)['path']).name
                for part in ('EI800','D65','Cross'):
                    self.assertNotIn(part, name)
            for bad in [dict(vibrance=-101), dict(vibrance=True), dict(vibrance=float('nan')),
                        dict(crossover=-1), dict(crossover=201), dict(crossover=2.5),
                        dict(spectral='yes'), dict(development='bad'), dict(development=[])]:
                with self.assertRaises(ValueError):
                    lib.process({**data, **bad}, False)


if __name__ == '__main__':
    unittest.main()
