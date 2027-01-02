"""Scattering, halation and backing at the undisturbed exposure stage."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from imaging import Frame, jpeg
from optics import apply_optics, extra_padding, SCATTER_FIELDS, scatter_settings
from portra import Adjustments, STOCKS


def expose(s, color=.88, pitch=7., boost=0.):
    stock = STOCKS[s.stock]
    a = np.full((17, 161, len(stock.gray)), .045, 'f')
    a[:, 81:] = color
    apply_optics(a, pitch, stock, boost, s)
    return a[8]


class ScatteringTests(unittest.TestCase):
    def test_validation_and_bypass(self):
        defaults = scatter_settings({})
        self.assertEqual(defaults, {k: getattr(Adjustments(), k) for k in SCATTER_FIELDS})
        self.assertEqual(scatter_settings(dict(scatter_on=False, scatter_amount=100)), defaults)
        for key, (_, lo, hi) in SCATTER_FIELDS.items():
            for value in (None, True, '30', lo-1, hi+1, lo+.25, np.inf, np.nan):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    scatter_settings({key: value, 'scatter_on': False})
        with self.assertRaises(ValueError):
            scatter_settings(dict(scatter_on=1))

    def test_stock_defaults_and_flat_fields(self):
        for key, stock in STOCKS.items():
            with self.subTest(stock=key):
                s = Adjustments(stock=key)
                off = replace(s, scatter_radius=200, scatter_color=100, scatter_backing=0)
                np.testing.assert_array_equal(expose(s), expose(off))
                self.assertEqual(extra_padding(off, stock, 5.), 0)
                flat = np.full((17, 53, len(stock.gray)), [1.3, .6, .11][:len(stock.gray)], 'f')
                changed = flat.copy()
                active = replace(off, halation='off', scatter_amount=200, scatter_threshold=-2)
                apply_optics(changed, 7., stock, 0., active)
                np.testing.assert_array_equal(changed, flat)
                self.assertTrue(np.isfinite(expose(active)).all())

    def test_daylight_wavelengths_and_backing(self):
        s = Adjustments(halation='off', scatter_amount=100)
        stock = expose(s)
        # A sunlit surface scatters above gray, below the legacy 800T threshold.
        self.assertGreater(expose(s, .52)[80, 0], .045)
        np.testing.assert_array_equal(expose(replace(s, scatter_threshold=3)),
                                      expose(replace(s, scatter_amount=0)))
        self.assertGreater(stock[80, 0], .045)
        self.assertLess(stock[81, 0], .88)
        self.assertGreater(stock[68, 0], expose(replace(s, stock='velvia50'))[68, 0])
        self.assertLess(stock[68, 0], expose(replace(s, stock='cinestill800t'))[68, 0])
        self.assertLess(stock[68, 0], expose(replace(s, scatter_radius=165))[68, 0])
        self.assertLess(stock[68, 0], expose(s, pitch=4.)[68, 0])
        bounce = expose(replace(s, scatter_backing=0)) - stock
        self.assertTrue(np.all(bounce[80] > 0.))
        tail = bounce[68] / bounce[80]
        self.assertTrue(tail[0] > tail[1] > tail[2])
        np.testing.assert_array_equal(bounce[81:], 0.)

    def test_colored_source_and_single_record(self):
        s = Adjustments(halation='off', scatter_amount=200, scatter_color=100)
        blue = [0., 0., 3.]
        glow = expose(s, blue)
        self.assertTrue(np.all(glow >= 0.))
        self.assertGreater(glow[80, 2], glow[80, 0])
        self.assertGreater(expose(replace(s, scatter_color=0), blue)[80, 0], glow[80, 0])
        for key in ('hp5plus', 'ir590mono'):
            mono = replace(s, stock=key)
            np.testing.assert_array_equal(expose(mono), expose(replace(mono, scatter_color=0)))

    def test_optical_paths_are_parallel(self):
        s = Adjustments(halation='off', scatter_amount=150, scatter_threshold=-1)
        custom = Adjustments(halation='custom', halo_radius=60, bloom=90, diffusion=40)
        source = expose(replace(s, scatter_amount=0))
        expected = expose(s) + (expose(custom) - source)
        combined = replace(custom, scatter_amount=150, scatter_threshold=-1)
        np.testing.assert_allclose(expose(combined), expected, atol=2e-7, rtol=0)

    def test_jpeg_source_and_banded_render(self):
        path = Path(self.enterContext(TemporaryDirectory())) / 'scene.jpg'
        rgb = np.full((2048, 145, 3), 34, 'u1')
        rgb[1015:1034, 55:110] = [250, 195, 98]
        jpeg(rgb, path, 95)
        frame = Frame.open(path)
        s = Adjustments(film_scale='35mm', emulsion='auto', scatter_amount=200, scatter_radius=200,
                        scatter_backing=0, scatter_threshold=-2, scatter_color=100, grain_size=150,
                        scanner='noritsu', density_detail=80, paper='crystal', paper_amount=25)
        full = frame.photo(s, tiff=True)
        crop = frame.photo(s, preview=True, detail=(.5, .5, 85, 138), tiff=True)
        np.testing.assert_allclose(full[955:1093, 30:115], crop, rtol=0, atol=1)
        np.testing.assert_array_equal(full, frame.photo(replace(s, emulsion='full'), tiff=True))
        np.testing.assert_array_equal(frame.photo(s, before=True), frame.photo(Adjustments(), before=True))
        self.assertFalse(np.array_equal(full, frame.photo(replace(s, scatter_amount=0), tiff=True)))
