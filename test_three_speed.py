"""Numerical checks for the three-speed grain and development controls."""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import tifffile
from PIL import Image
from app import Library, VERSION
from imaging import Frame
from portra import Adjustments, add_populations, develop, population_response
from stocks import STOCKS


class ThreeSpeedTests(unittest.TestCase):
    def test_preserve_expected_density(self):
        p = np.linspace(0, 1, 5001)
        for reversal in (True, False):
            q = population_response(p, reversal)
            np.testing.assert_allclose(q.mean(axis=0), p, atol=1e-12)
            self.assertGreaterEqual(q.min(), 0)
            self.assertLessEqual(q.max(), 1)

    def test_modes(self):
        pixels = np.random.default_rng(5).integers(1500, 40000, (352, 512, 3), dtype=np.uint16)
        f = Frame(pixels, 1., 'Test', 100, 37, 0.)
        baseline = Adjustments()
        auto = replace(baseline, emulsion='auto')
        full = replace(baseline, emulsion='full')
        for tiff in (False, True):
            original = f.photo(baseline, tiff=tiff)
            result = f.photo(full, tiff=tiff)
            np.testing.assert_array_equal(result, f.photo(auto, tiff=tiff))
            self.assertFalse(np.array_equal(original, result))
            native = f.photo(auto, tiff=tiff, preview=True, detail=(.5, .5, 320, 240))
            np.testing.assert_allclose(result[56:296, 96:416], native, rtol=0, atol=1)
        for kwargs in ({'strength': 0.}, {'grain': 0.}, {'strength': 0., 'scan_enabled': True}):
            np.testing.assert_array_equal(f.photo(replace(baseline, **kwargs)),
                                          f.photo(replace(full, **kwargs)))
        np.testing.assert_array_equal(f.photo(baseline, before=True), f.photo(full, before=True))
        self.assertFalse(np.array_equal(f.photo(auto, preview=True), f.photo(full, preview=True)))

    def test_every_stock(self):
        for stock in STOCKS.values():
            for quick in (True, False):
                layers = [np.full((115, 97), base+.75, dtype='f') for base in stock.base]
                add_populations(layers, 56000/4896, (215, 170), 42, 1., stock, quick)
                for a, base in zip(layers, stock.base):
                    self.assertTrue(np.isfinite(a).all())
                    self.assertGreater(a.std(), .001)
                    self.assertAlmostEqual(a.mean(), base+.75, delta=.008)

    def test_export_and_reject_invalid_choice(self):
        with TemporaryDirectory() as d:
            p = Path(d) / 'test.png'
            Image.linear_gradient('L').convert('RGB').save(p)
            library = Library([p], Path(d)/'scratch')
            data = dict(id=library.current, emulsion='auto', format='jpeg')
            path = Path(library.process(data, True)['path'])
            self.assertIn('ThreeSpeed', path.name)
            alternate = Path(library.process(dict(data, emulsion='full'), True)['path'])
            self.assertEqual(path.read_bytes(), alternate.read_bytes())
            with self.assertRaises(ValueError):
                library.process(dict(data, emulsion='invalid'), False)

    def test_grain_size_changes_with_exposure_and_enlargement(self):
        # Pixel correlation tracks spatial scale independent of amplitude.
        for key in ('portra400', 'ir590aero', 'hp5plus'):
            s = STOCKS[key]

            def correlation(exposure, scale):
                fraction = 1 - exposure if s.reversal else exposure
                pitch = Adjustments(film_scale=scale).film_pitch(56000 / 4896)
                layers = [np.full((150, 192), b + fraction * s.capacity, dtype='f')
                          for b in s.base]
                add_populations(layers, pitch, (0, 0), 31, 1., s, False)
                return np.corrcoef(layers[0][1:].ravel(), layers[0][:-1].ravel())[1, 0]

            shadow = correlation(.1, '645')
            self.assertGreater(shadow, correlation(.9, '645') + .2)
            self.assertGreater(correlation(.1, '35mm'), shadow + .08)

    def test_redistribution_only_near_edges_of_color_records(self):
        for s in STOCKS.values():
            count = s.sensitivity.shape[0]
            target = np.full((10, 192, count), .18, dtype='f')
            target[:, :96, 0] = .05
            plain = np.array(develop(target.copy(), 6., s))
            coupled = np.array(develop(target.copy(), 6., s, interlayer=True))
            if count == 1:
                np.testing.assert_array_equal(plain, coupled)
                continue
            delta = np.abs(plain - coupled)
            self.assertLessEqual(delta.max(), .025001)
            self.assertGreater(delta[1:, :, 94:98].max(), 1e-6)
            np.testing.assert_array_equal(delta[:, :, :40], 0)
            np.testing.assert_array_equal(delta[:, :, -40:], 0)

    def test_scaled_crop_across_a_band_and_bypass(self):
        # A 4096-wide render uses 390-row bands. The crop crosses that boundary.
        pixels = np.random.default_rng(1).integers(2000, 65535, (450, 4096, 3), dtype=np.uint16)
        f = Frame(pixels, 1.7, 'Test', 100, 3, 0.)
        cfg = Adjustments(stock='cinestill800t', emulsion='auto', interlayer=True,
                          film_scale='35mm')
        crop = dict(detail=(.5, 390/450, 320, 100), tiff=True)
        original = replace(cfg, film_scale='645', interlayer=False, emulsion='classic')
        np.testing.assert_array_equal(f.photo(cfg, before=True, **crop),
                                      f.photo(original, before=True, **crop))
        np.testing.assert_array_equal(f.photo(replace(cfg, strength=0.), **crop),
                                      f.photo(replace(original, strength=0.), **crop))
        full = f.photo(cfg, tiff=True)
        self.assertEqual(full.shape, pixels.shape)
        np.testing.assert_allclose(f.photo(cfg, preview=True, **crop),
                                   full[340:440, 1888:2208], rtol=0, atol=1)

    def test_version_and_development_metadata(self):
        with TemporaryDirectory() as d:
            path = Path(d) / 'frame.png'
            Image.linear_gradient('L').convert('RGB').save(path)
            lib = Library([path], Path(d) / 'scratch')
            self.assertEqual(lib.state()['version'], VERSION)
            self.assertRegex(VERSION, r'^\d+\.\d+\.\d+$')
            settings = dict(id=lib.current, film_scale='35mm', interlayer=True,
                            format='tiff', grain=0, emulsion='auto')
            dest = Path(lib.process(settings, True)['path'])
            self.assertIn('35mm-Interlayer', dest.name)
            self.assertNotIn('ThreeSpeed', dest.name)
            with tifffile.TiffFile(dest) as tif:
                self.assertIn('interlayer effect', tif.pages[0].description)
            mono = lib.process(dict(settings, stock='hp5plus'), True)
            self.assertNotIn('Interlayer', Path(mono['path']).name)
            clean = lib.process(dict(settings, strength=0), True)
            self.assertEqual(Path(clean['path']).name, 'frame-Clean.tif')
            for invalid in (dict(film_scale=[]), dict(film_scale='35'), dict(interlayer='yes')):
                with self.assertRaises(ValueError):
                    lib.process({**settings, **invalid}, False)


if __name__ == '__main__':
    unittest.main()
