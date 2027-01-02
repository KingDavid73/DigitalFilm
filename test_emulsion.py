"""Stock structure, preview alignment and file delivery."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from emulsion import STRUCTURE, grain_modulation, structure_settings
from imaging import Frame
from portra import Adjustments, STOCKS, render

ORGANIC = dict(grain_size=130, grain_clump=50, grain_tone=-25, dye_spread=35, film_detail=-20)


def image(rgb, settings, before=False, seed=134, proxy=False):
    return render(rgb.copy(), settings, 0., 5., (0, 0), seed, before=before,
                  xe1_ir=STOCKS[settings.stock].infrared, preview_proxy=proxy)


class EmulsionTests(unittest.TestCase):
    def test_defaults_and_validation(self):
        self.assertEqual(structure_settings({}), {k: getattr(Adjustments(), k) for k in STRUCTURE})
        self.assertEqual(structure_settings(ORGANIC), ORGANIC)
        self.assertEqual(structure_settings(dict(ORGANIC, structure_on=False)), structure_settings({}))
        with self.assertRaises(ValueError):
            structure_settings({'structure_on': 1})
        for key, (_, lo, hi) in STRUCTURE.items():
            for value in (None, True, '80', hi+1, lo-1, lo+.5, np.inf, np.nan):
                with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                    structure_settings({key: value})

    def test_stock_paths_and_bypass(self):
        rgb = np.random.default_rng(25).uniform(.01, .7, (25, 31, 3)).astype('f')
        for key in STOCKS:
            with self.subTest(stock=key):
                stock = Adjustments(stock=key, emulsion='auto')
                active = replace(stock, **ORGANIC)
                for proxy in (True, False):
                    out = image(rgb, active, proxy=proxy)
                    self.assertTrue(np.isfinite(out).all())
                    self.assertGreater(abs(out-image(rgb, stock, proxy=proxy)).mean(), .0001)
                np.testing.assert_array_equal(image(rgb, stock, True), image(rgb, active, True))
                np.testing.assert_array_equal(image(rgb, replace(stock, strength=0)),
                                              image(rgb, replace(active, strength=0)))

    def test_detail_without_grain(self):
        flat = np.full((41, 61, 3), .16, 'f')
        chart = flat.copy()
        chart[:, ::2] = .12
        stock = Adjustments(grain=0.)
        silent = replace(stock, grain_size=200, grain_tone=50, grain_clump=90)
        original = image(chart, stock)
        np.testing.assert_array_equal(image(chart, silent), original)
        for opt in (dict(dye_spread=100), dict(film_detail=-100), dict(film_detail=100)):
            s = replace(silent, **opt)
            np.testing.assert_allclose(image(flat, stock), image(flat, s), rtol=0, atol=1e-6)
            delta = image(chart, s).std(axis=1).mean() - original.std(axis=1).mean()
            self.assertGreater(delta if opt.get('film_detail') == 100 else -delta, .0001)

    def test_density_bias_follows_scene_light_on_positive_and_negative(self):
        for key, stock in STOCKS.items():
            sign = -1 if stock.reversal else 1
            layers = [pivot + sign * np.array([-.2, 0., .2], 'f') for pivot in stock.gray]
            for bias in (-100, 100):
                for gain in grain_modulation(layers, stock, Adjustments(grain_tone=bias), None):
                    with self.subTest(stock=key, bias=bias):
                        self.assertAlmostEqual(gain[1], 1., places=6)
                        self.assertGreater((gain[2]-gain[0])*bias, 0.)

    def test_spatial_scale_and_clustering(self):
        gray = np.full((224, 320, 3), .18, 'f')

        def correlation(a):
            return np.corrcoef(a[:, :-1].ravel(), a[:, 1:].ravel())[0, 1]

        def variation(a):
            blocks = a.reshape(28, 8, 40, 8).std(axis=(1, 3))
            return blocks.std()/blocks.mean()

        for mode in ('classic', 'full'):
            s = Adjustments(emulsion=mode)
            fine = image(gray, replace(s, grain_size=70))[..., 1]
            coarse = image(gray, replace(s, grain_size=180))[..., 1]
            self.assertGreater(correlation(coarse), correlation(fine)+.05)
            opt = replace(s, grain_clump=90)
            clustered = image(gray, opt)
            np.testing.assert_array_equal(clustered, image(gray, opt))
            self.assertFalse(np.array_equal(clustered, image(gray, opt, seed=233)))
            self.assertGreater(variation(clustered[..., 1]), 1.3*variation(image(gray, s)[..., 1]))

    def test_crop_coordinates_and_master_reuse(self):
        pixels = np.random.default_rng(7).integers(121, 64300, (321, 505, 3), dtype='uint16')
        frame = Frame(pixels, 1.6, 'Test', 200, 21, 0.)
        s = Adjustments(chemistry=70, interlayer=True, paper='crystal', paper_amount=48,
                        scanner='noritsu', film_scale='35mm', master_negative=True, emulsion='auto',
                        grain_size=200, grain_clump=100, grain_tone=-100, dye_spread=100, film_detail=100)
        for mode in ('classic', 'auto'):
            opt = replace(s, emulsion=mode)
            full = frame.photo(opt, tiff=True)
            crop = frame.photo(opt, preview=True, detail=(.5, .5, 103, 105), tiff=True)
            np.testing.assert_allclose(crop, full[108:213, 201:304], atol=1, rtol=0)
        master = frame.photo(s, 320, tiff=True)
        np.testing.assert_array_equal(master, frame.photo(replace(s, emulsion='full'), 320, tiff=True))
        for key, (default, _, _) in STRUCTURE.items():
            changed = frame.photo(replace(s, **{key: default}), 320, tiff=True)
            self.assertFalse(np.array_equal(master, changed), key)

    def test_export_and_proof(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        source = folder / 'frame.png'
        Image.fromarray(np.random.default_rng(7).integers(0, 255, (321, 505, 3), dtype='uint8')).save(source)
        lib = Library([source], folder, drop_folder=folder / 'saved')
        data = dict(id=lib.current, format='jpeg', edge=320, stock='portra400', emulsion='auto',
                    master_negative=True, **ORGANIC)
        proof = lib.process(data, True, render_proof=True)[0]
        path = Path(lib.process(data, True)['path'])
        self.assertIn('-Grain-Detail', path.name)
        self.assertEqual(proof, path.read_bytes())
        off = Path(lib.process(dict(data, structure_on=False), True)['path'])
        self.assertNotIn('-Grain-Detail', off.name)
        self.assertNotEqual(proof, off.read_bytes())
        with tifffile.TiffFile(lib.process(dict(data, format='tiff'), True)['path']) as tif:
            desc = tif.pages[0].description
            self.assertIn('grain size 130% clump 50% tone -25%', desc)
            self.assertIn('dye spread 35% edge contrast -20%', desc)
