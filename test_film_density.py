"""Regression tests for the developed density stage and its graph."""
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from development import portra_variant
from film_density import (DENSITY_FIELDS, density_color, density_graph, density_settings,
                          density_table)
from imaging import Frame
from portra import Adjustments, STOCKS, develop, render

DEPTH = dict(film_toe=20, film_midtones=45, film_shoulder=40, density_color=55, density_detail=60)


class FilmDensityTests(unittest.TestCase):
    def test_defaults_and_validation(self):
        self.assertEqual(density_settings({}), {k: getattr(Adjustments(), k) for k in DENSITY_FIELDS})
        self.assertEqual(density_settings(DEPTH), DEPTH)
        self.assertEqual(density_settings(dict(DEPTH, density_on=False)), density_settings({}))
        for k in DENSITY_FIELDS:
            for v in (None, True, 1.2, '0', 101, -101, np.inf, np.nan):
                with self.subTest(key=k, value=v), self.assertRaises(ValueError):
                    density_settings({k: v})
        with self.assertRaises(ValueError):
            density_settings(dict(density_on=0))

    def test_all_curves_bounded_monotonic_and_anchored(self):
        profiles = [(k, s, 'normal') for k, s in STOCKS.items()]
        profiles.extend(('portra400', portra_variant(d), d) for d in ('push', 'pull', 'over', 'under'))
        for key, stock, mode in profiles:
            with self.subTest(stock=key, development=mode):
                s = Adjustments(stock=key, development=mode)
                base = stock.density_table
                self.assertIs(density_table(stock, s), base)
                sign = -1 if stock.reversal else 1
                for a, b, c in product((-100, 100), repeat=3):
                    changed = replace(s, film_toe=a, film_midtones=b, film_shoulder=c)
                    table = density_table(stock, changed)
                    self.assertGreaterEqual((sign * np.diff(table, axis=1)).min(), -1e-6)
                    self.assertTrue((table.min(axis=1) >= base.min(axis=1)-1e-6).all())
                    self.assertTrue((table.max(axis=1) <= base.max(axis=1)+1e-6).all())
                    curves = density_graph(changed)
                    self.assertAlmostEqual(curves['stock'][40], curves['edit'][40], delta=2e-5)
                for name, pos, direction in [('film_toe', 12, 1), ('film_shoulder', 64, -1)]:
                    g = density_graph(replace(s, **{name: 90}))
                    self.assertGreater((g['edit'][pos]-g['stock'][pos])*sign*direction, 0.)
                    self.assertEqual(g['edit'][80-pos], g['stock'][80-pos])
                g = density_graph(replace(s, film_midtones=90))
                self.assertGreater(abs(g['edit'][42]-g['edit'][38]),
                                   abs(g['stock'][42]-g['stock'][38]))

    def test_density_color_preserves_neutral_response(self):
        ramp = np.linspace(-3., 3., 301, dtype='f')[None, :, None]
        for key, stock in STOCKS.items():
            if len(stock.gray) == 1:
                continue
            with self.subTest(stock=key):
                s = Adjustments(stock=key, density_color=100, film_shoulder=50)
                bias = np.asarray(stock.reference, 'f') + np.log10(stock.sensitivity.sum(axis=1))
                original = ramp + bias
                shifted = original.copy()
                density_color(shifted, s)
                np.testing.assert_allclose(shifted, original, atol=1e-6, rtol=0)

    def test_saturated_color_cannot_reverse_record_exposure(self):
        # For each color, increase all three original exposures in lockstep.
        offsets = np.array([[0., -2.5, -1.], [-1., 0., -1.], [-4., -1., 0.],
                            [0., 0., -3.], [-2., 0., -.02]], dtype='f')
        values = np.linspace(-3., 3., 601, dtype='f')[:, None, None] + offsets[None, :, :]
        for key, stock in STOCKS.items():
            if len(stock.gray) == 1:
                continue
            bias = np.asarray(stock.reference, 'f') + np.log10(stock.sensitivity.sum(axis=1))
            for mid, color in [(0, 100), (100, 100), (100, -100), (65, 75)]:
                with self.subTest(key=key, mid=mid, color=color):
                    records = values + bias
                    density_color(records, Adjustments(stock=key, film_midtones=mid, density_color=color))
                    self.assertGreater(np.min(np.diff(records, axis=0)), 0.)

    def test_color_and_microcontrast_change_direction(self):
        stock = STOCKS['portra400']
        positions = np.array([-1.6, 0., 1.75], 'f')[None, :, None]
        x = stock.reference + positions + np.array([.06, 0., -.06], 'f')
        for direction in (-100, 100):
            y = x.copy()
            density_color(y, Adjustments(density_color=direction))
            change = (np.ptp(y, axis=-1) - np.ptp(x, axis=-1))[0] * direction
            self.assertTrue(change[0] < 0 < change[1] and change[2] < 0)

        wave = np.sin(np.arange(192, dtype='f') * (.125*np.pi))[None, :, None]
        for level, sign in [(.008, -1), (.18, 1), (5., -1)]:
            records = np.repeat(level * (1.+.05*wave), 3, axis=2)
            def variation(amount):
                s = Adjustments(density_detail=amount)
                return develop(records.copy(), 5., stock, settings=s)[1][0, 24:-24].std()
            self.assertGreater((variation(90)-variation(-90))*sign, 0)

    def test_every_stock_and_exact_bypass(self):
        chart = np.random.default_rng(5).uniform(.015, .8, (25, 31, 3)).astype('f')
        for key, stock in STOCKS.items():
            def draw(s, before=False):
                return render(chart.copy(), s, 0., 7., (0, 0), 26, before=before, xe1_ir=stock.infrared)
            with self.subTest(stock=key):
                base = Adjustments(stock=key, grain=0)
                active = replace(base, **DEPTH)
                changed = draw(active)
                self.assertTrue(np.isfinite(changed).all())
                self.assertGreater(abs(changed - draw(base)).mean(), .0001)
                np.testing.assert_array_equal(draw(base, True), draw(active, True))
                np.testing.assert_array_equal(draw(replace(base, strength=0)),
                                              draw(replace(active, strength=0)))
                if len(stock.gray) == 1:
                    np.testing.assert_array_equal(draw(base), draw(replace(base, density_color=100)))

    def test_crop_and_master_cache(self):
        pixels = np.random.default_rng(1).integers(121, 64300, (321, 505, 3), dtype='uint16')
        frame = Frame(pixels, 1.6, 'Test', 200, 21, 0.)
        s = Adjustments(**DEPTH, chemistry=115, spectral_light='tungsten', development='push',
                        interlayer=True, paper='crystal', paper_amount=55, scanner='noritsu',
                        film_scale='35mm', master_negative=True, emulsion='auto',
                        grain_size=130, grain_clump=50, grain_tone=-25, dye_spread=35, film_detail=-20)
        full = frame.photo(s, tiff=True)
        detail = frame.photo(s, preview=True, detail=(.5, .5, 103, 105), tiff=True)
        np.testing.assert_allclose(detail, full[108:213, 201:304], atol=1, rtol=0)
        master = frame.photo(s, 320, tiff=True)
        np.testing.assert_array_equal(master, frame.photo(replace(s, emulsion='full'), 320, tiff=True))
        for key in DENSITY_FIELDS:
            changed = frame.photo(replace(s, **{key: 0}), 320, tiff=True)
            self.assertFalse(np.array_equal(master, changed), key)

    def test_graph_proof_and_export(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        source = folder / 'frame.png'
        Image.fromarray(np.random.default_rng(7).integers(0, 255, (321, 505, 3), dtype='uint8')).save(source)
        lib = Library([source], folder, drop_folder=folder / 'saved')
        data = dict(id=lib.current, format='jpeg', edge=320, stock='portra400', emulsion='auto',
                    master_negative=True, density_graph=True, **DEPTH)
        graph = 'X-Film-Density'
        _, headers = lib.process(data, False)
        self.assertEqual(json.loads(headers[graph]), density_graph(Adjustments(**DEPTH)))
        for opts in (dict(density_graph=False), dict(strength=0), dict(before=True), dict(view='thumb')):
            self.assertNotIn(graph, lib.process(dict(data, **opts), False)[1])
        bypass = json.loads(lib.process(dict(data, density_on=False), False)[1][graph])
        self.assertEqual(bypass['edit'], bypass['stock'])
        proof = lib.process(data, True, render_proof=True)[0]
        path = Path(lib.process(dict(data, difference='density'), True)['path'])
        self.assertIn('-Density', path.name)
        self.assertEqual(proof, path.read_bytes())
        off = Path(lib.process(dict(data, density_on=False), True)['path'])
        self.assertNotIn('-Density', off.name)
        self.assertNotEqual(proof, off.read_bytes())
        with tifffile.TiffFile(lib.process(dict(data, format='tiff'), True)['path']) as tif:
            self.assertIn('film density toe +20 midtones +45 shoulder +40 color +55 microcontrast +60',
                          tif.pages[0].description)
