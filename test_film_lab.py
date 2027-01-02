"""Negative metering, roll locks, printer lights and development checks."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import json

import numpy as np
from PIL import Image

from app import Library
from film_lab import lab_settings, process_exposure
from imaging import Frame
from portra import Adjustments, STOCKS, render


AUTO = Adjustments(lab_mode='auto', lab_compensation=100, lab_balance=100, grain=0.)


def patch(rgb):
    pixels = np.broadcast_to(np.rint(np.array(rgb) * 65535).astype('uint16'), (29, 43, 3)).copy()
    return Frame(pixels, 1., 'Lab', 100, 27, 0.)


def varied_frame():
    pixels = np.random.default_rng(271).integers(100, 50300, (321, 505, 3), dtype='uint16')
    pixels[:150] //= 6
    return Frame(pixels, 1., 'Lab', 100, 27, 0.)


class FilmLabTests(TestCase):
    def test_validation_and_bypass(self):
        defaults = lab_settings({})
        self.assertEqual(Adjustments(**defaults), Adjustments())
        data = dict(lab_mode='locked', lab_lock=[1., .125, -.2], lab_ei=.4,
                    lab_process=-1, lab_red=5, lab_green=-10, lab_blue=3)
        self.assertEqual(lab_settings(data)['lab_lock'], (1., .125, -.2))
        self.assertEqual(lab_settings(dict(data, lab_on=False)), defaults)
        for k, v in [('lab_mode', 'custom'), ('lab_mode', None), ('lab_lock', []),
                     ('lab_lock', [0] * 2), ('lab_lock', [1, 2, True]), ('lab_lock', [0, 0, np.nan]),
                     ('lab_lock', [0, 0, -5]), ('lab_on', 1), ('lab_process', 1.5), ('lab_red', True),
                     ('lab_ei', .05), ('lab_ei', np.inf), ('lab_ei', 2.1), ('lab_green', 26),
                     ('lab_balance', '1'), ('lab_compensation', -1), ('lab_blue', -26)]:
            with self.subTest(field=k, value=v), self.assertRaises(ValueError):
                lab_settings(dict(data, **{k: v}))

    def test_meter_reads_the_developed_stock(self):
        f = patch(.18)
        s = replace(AUTO, lab_ei=-1.)
        self.assertGreater(min(f.lab_meter(s)), .8)
        self.assertLess(max(f.lab_meter(replace(s, lab_ei=1.))), -.8)
        pushed = replace(s, lab_process=1)
        self.assertLess(max(f.lab_meter(pushed)), min(f.lab_meter(s)))
        self.assertNotEqual(f.lab_meter(s), f.lab_meter(replace(s, stock='velvia50')))
        self.assertNotEqual(f.lab_meter(s), f.lab_meter(replace(s, film_midtones=100)))
        # Measuring the grainless film is independent of the output treatment.
        other = replace(s, grain=1., scanner='frontier', paper='pearl', lab_red=12)
        self.assertEqual(f.lab_meter(s), f.lab_meter(other))
        self.assertEqual(f.lab_meter(s), f.lab_meter(replace(s, lab_compensation=0, lab_balance=0)))

    def test_balance_responds_to_cast(self):
        f = patch([.30, .18, .12])
        no_color = f.photo(replace(AUTO, lab_balance=0))[0, 0]
        balanced = f.photo(AUTO)[0, 0]
        self.assertLess(np.ptp(balanced), .5 * np.ptp(no_color))
        uncorrected = replace(AUTO, lab_mode='off')
        np.testing.assert_array_equal(f.photo(uncorrected),
                                      f.photo(replace(AUTO, lab_balance=0, lab_compensation=0)))
        self.assertGreater(patch(.04).lab_meter(AUTO)[0], 0.)

    def test_lock_one_frame_for_a_roll(self):
        dark, light = patch(.09), patch(.32)
        locked = replace(AUTO, lab_mode='locked', lab_lock=dark.lab_meter(AUTO))
        np.testing.assert_array_equal(dark.photo(locked), dark.photo(AUTO))
        measured = light.photo(AUTO)
        with mock.patch.object(light, 'lab_meter', side_effect=AssertionError):
            self.assertGreater(light.photo(locked).mean(), measured.mean()+20.)
            self.assertLess(light.photo(replace(locked, lab_compensation=0)).mean(),
                            light.photo(locked).mean())
            off = Adjustments(grain=0)
            np.testing.assert_array_equal(light.photo(replace(AUTO, strength=0)),
                                          light.photo(replace(off, strength=0)))
            np.testing.assert_array_equal(light.photo(AUTO, before=True), light.photo(off, before=True))

    def test_rgb_points_on_scans_and_paper(self):
        f = patch(.18)
        for stock in ('portra400', 'velvia50', 'switchazure'):
            for medium in ('off', 'endura'):
                s = Adjustments(stock=stock, grain=0., paper=medium)
                ref = f.photo(s)[0, 0].astype('i2')
                for c, key in enumerate(('lab_red', 'lab_green', 'lab_blue')):
                    with self.subTest(stock=stock, medium=medium, key=key):
                        changed = f.photo(replace(s, **{key: 6}))[0, 0] - ref
                        self.assertGreater(changed[c], 0.)
                        self.assertEqual(changed.argmax(), c)
        mono = replace(AUTO, stock='trix400', lab_red=9)
        silver = f.photo(mono)
        np.testing.assert_array_equal(silver[..., 0], silver[..., 2])
        np.testing.assert_array_equal(silver, f.photo(replace(mono, lab_red=3, lab_green=3, lab_blue=3)))

    def test_processing_preserves_tone_order_for_every_stock(self):
        ramp = np.linspace(-6, 4, 601, dtype='f')
        for key, stock in STOCKS.items():
            with self.subTest(stock=key):
                gray = np.full((3, 5, 3), .18, dtype='f')
                levels = []
                for stops in range(-2, 3):
                    x = np.repeat(ramp[:, None], len(stock.gray), axis=1)
                    process_exposure(x, stock, stops)
                    self.assertTrue((np.diff(x, axis=0) > 0).all())
                    s = Adjustments(stock=key, lab_process=stops, grain=0., halation='off')
                    out = render(gray.copy(), s, 0., 6., (0, 0), 77, xe1_ir=stock.infrared)
                    levels.append(out.mean())
                self.assertTrue((np.diff(levels) > 0).all())

    def test_native_crop_and_master_share_meter(self):
        samples = np.random.default_rng(27).integers(32, 56000, (1080, 384, 3), dtype='uint16')
        samples[720:] //= 7
        f = Frame(samples, 1., 'Lab', 100, 27, 0.)
        s = replace(AUTO, lab_ei=-.7, lab_process=1, lab_red=3, grain=.9, master_negative=True,
                    film_scale='35mm', emulsion='auto', paper='endura', paper_amount=45,
                    scanner='noritsu', density_color=45, grain_clump=50)
        with mock.patch.object(f, 'lab_meter', wraps=f.lab_meter) as meter:
            master = f.photo(s, tiff=True)
            self.assertEqual(meter.call_count, 1)
        # The crop straddles two bands and contains much darker tones than
        # the top half. Measuring the crop separately would brighten it.
        crop = f.photo(s, preview=True, tiff=True, detail=(.5, 1015/1080, 108, 108))
        np.testing.assert_allclose(crop, master[961:1069, 138:246], atol=1, rtol=0)
        np.testing.assert_array_equal(f.photo(s, 320, tiff=True),
                                      f.photo(replace(s, emulsion='full'), 320, tiff=True))
        same = replace(s, lab_mode='locked', lab_lock=f.lab_meter(s), master_negative=False)
        np.testing.assert_array_equal(master, f.photo(same, tiff=True))

    def test_meter_header_round_trip_and_proof(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        source = folder / 'frame.png'
        Image.fromarray((varied_frame().pixels >> 8).astype('uint8')).save(source)
        lib = Library([source], folder, drop_folder=folder / 'saved')
        data = dict(id=lib.current, format='jpeg', edge=320, stock='portra400', lab_mode='auto',
                    lab_ei=.4, lab_process=-1, lab_meter=True)
        preview, headers = lib.process(data, False)
        lock = json.loads(headers['X-Lab-Lock'])
        self.assertEqual(len(lock), 3)
        frozen = dict(data, lab_mode='locked', lab_lock=lock)
        self.assertEqual(preview, lib.process(frozen, False)[0])
        for opts in (dict(lab_meter=False), dict(lab_mode='off'), dict(strength=0),
                     dict(lab_on=False), dict(before=True), dict(view='thumb')):
            self.assertNotIn('X-Lab-Lock', lib.process(dict(data, **opts), False)[1])
        proof = lib.process(data, True, render_proof=True)[0]
        path = Path(lib.process(frozen, True)['path'])
        self.assertEqual(proof, path.read_bytes())
