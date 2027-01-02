"""Gray-card references, scan matching, and portable film recipes."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library, without_group
from film_calibration import (GRAY_RANGES, KNOTS, calibration_settings, card_ev, match_scan,
                              stock_info)
from film_library import CURATED
from imaging import Frame, encode
from portra import Adjustments, STOCKS, develop
from sessions import _validate_edit

MATCH = (5, 71, 137, 203, 255, 0, 60, 123, 188, 244, 8, 70, 126, 190, 240)


class CalibrationTests(unittest.TestCase):
    def test_production_gray_card_targets(self):
        gray = np.full((15, 21, 3), .18, dtype='f')
        for k, s in STOCKS.items():
            with self.subTest(stock=k):
                if k not in GRAY_RANGES:
                    self.assertIsNone(stock_info(k))
                    continue
                setting = Adjustments(stock=k, calibration_stock=100, halation='off')
                target = sum(GRAY_RANGES[k])/2.
                density = develop(gray.copy(), 9., s, settings=setting)
                np.testing.assert_allclose(density[0], target, atol=2e-6)
                # A common horizontal exposure shift preserves the native color bias.
                neutral = replace(setting, calibration_stock=0)
                other = develop(gray * np.float32(2.**card_ev(k)), 9., s, settings=neutral)
                np.testing.assert_array_equal(density, other)

    def test_validation_and_portability(self):
        data = dict(calibration_stock=60, calibration_curve=list(MATCH), calibration_amount=80)
        recipe = dict(data, lab_lock=[.2, -.1, .4], lab_mode='locked', scatter_amount=130,
                      scatter_radius=170, lab_process=1, lab_ei=-.6)
        _validate_edit(json.loads(json.dumps(recipe)))
        self.assertEqual(calibration_settings(dict(data, calibration_on=False)), calibration_settings({}))
        opt = Adjustments(**calibration_settings(data))
        self.assertEqual(without_group(opt, 'calibration'), Adjustments())
        for key, invalid in [('calibration_stock', True), ('calibration_on', 0),
                             ('calibration_amount', 36.1), ('calibration_amount', 101),
                             ('calibration_curve', list(MATCH[:-1])), ('calibration_curve', [256]*15),
                             ('calibration_curve', [255, 0, 100, 200, 255]*3),
                             ('calibration_curve', [None]*15), ('calibration_curve', 'abc'),
                             ('lab_lock', [1., np.nan, .2]), ('scatter_radius', -1)]:
            with self.subTest(key=key, v=invalid), self.assertRaises(ValueError):
                _validate_edit({**recipe, key:invalid})

    def test_scan_match_is_monotonic_and_preserves_headroom(self):
        ramp = np.linspace(-.1, 1.5, 1024, dtype='f')[None, :, None].repeat(3, axis=2)
        s = Adjustments(calibration_curve=MATCH, calibration_amount=100)
        self.assertIs(match_scan(ramp, replace(s, calibration_amount=0), False), ramp)
        self.assertIs(match_scan(ramp, replace(s, calibration_curve=KNOTS*3), False), ramp)
        a = match_scan(ramp, s, False)
        self.assertTrue(np.all(np.diff(a,axis=1)>=-1e-6))
        self.assertGreater(a.min(axis=2).max(), 1.)
        self.assertLess(a.max(axis=2).min(), 0.)
        mono = match_scan(ramp, s, True)
        np.testing.assert_array_equal(mono[..., 0], mono[..., 2])
        mixed = match_scan(ramp, replace(s, calibration_amount=50), False)
        np.testing.assert_allclose(mixed, (a+ramp)*.5, atol=2e-7)
        values = np.array(KNOTS, 'f')/255
        rgb = np.where(values<=.04045, values/12.92, ((values+.055)/1.055)**2.4)
        points = match_scan(rgb[None, :, None].repeat(3, axis=2), s, False)
        np.testing.assert_array_equal(encode(points, False)[0].T.ravel(), MATCH)

    def test_combined_render_crops_and_master(self):
        rng = np.random.default_rng(95)
        frame = Frame(rng.integers(42, 65280, (321, 505, 3), dtype='uint16'), 1.7, 'Test', 200, 21, .1)
        s = Adjustments(stock='portra400', lab_mode='auto', lab_ei=-1, lab_process=1,
                        lab_red=-3, lab_green=2, scatter_amount=140, scatter_backing=38,
                        calibration_stock=65, calibration_curve=MATCH, calibration_amount=72,
                        chemistry=40, density_color=20, density_detail=35, grain_clump=30,
                        paper='endura', paper_amount=40, scanner='frontier', film_scale='35mm',
                        master_negative=True, emulsion='auto')
        full = frame.photo(s, tiff=True)
        tile = frame.photo(s, preview=True, detail=(.5, .5, 103, 105), tiff=True)
        np.testing.assert_allclose(tile, full[108:213, 201:304], atol=1, rtol=0)
        a = frame.photo(s, 320, tiff=True)
        np.testing.assert_array_equal(a, frame.photo(replace(s, emulsion='full'), 320, tiff=True))
        for group in ('lab', 'scatter', 'calibration'):
            opt = without_group(s, group)
            self.assertFalse(np.array_equal(a, frame.photo(opt, 320, tiff=True)))
        for mode in (dict(strength=0, grain=0), dict()):
            opt = replace(s, **mode)
            plain = without_group(without_group(without_group(opt, 'lab'), 'scatter'), 'calibration')
            np.testing.assert_array_equal(frame.photo(opt, 320, before=not mode),
                                          frame.photo(plain, 320, before=not mode))

    def test_curated_and_reference_delivery(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        path = root/'photo.png'
        pixels = np.random.default_rng(95).integers(15, 242, (321, 505, 3), dtype='uint8')
        Image.fromarray(pixels).save(path)
        lib = Library([path], root, drop_folder=root/'out', preference=root/'prefs.json')
        data = dict(id=lib.current, edge=320, format='jpeg', emulsion='auto')
        looks = {lib.process(dict(data, stock=look['stock'], **look['settings']), False)[0]
                 for look in CURATED}
        self.assertEqual(len(looks), 7)
        settings = dict(data, stock='portra400', master_negative=True, calibration_stock=100,
                        calibration_curve=list(MATCH), calibration_amount=70, scatter_amount=80,
                        lab_mode='locked', lab_lock=[.37, .11, .13], lab_process=1)
        normal = lib.process(settings, False)[0]
        for group in ('calibration', 'lab', 'scatter'):
            diff = lib.process(dict(settings, difference=group), False)[0]
            self.assertNotEqual(normal, diff)
        proof = lib.process(settings, True, render_proof=True)[0]
        saved = Path(lib.process(dict(settings, difference='calibration'), True)['path'])
        self.assertEqual(proof, saved.read_bytes())
        result = lib.process(dict(settings, format='tiff'), True)
        with tifffile.TiffFile(result['path']) as tif:
            for note in ('lab locked', 'gray card 100%', 'scan match 70%', 'scatter 80%'):
                self.assertIn(note, tif.pages[0].description)
