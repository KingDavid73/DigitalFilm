"""Native-film export order, cache isolation and scanner workflow regressions."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import tifffile

from app import Library
from imaging import Frame, encode, jpeg, resize_linear
from local_light import LocalLight
from portra import Adjustments


class MasterTests(unittest.TestCase):
    def setUp(self):
        pixels = np.random.default_rng(73).integers(120, 63500, (321, 505, 3), dtype='uint16')
        self.frame = Frame(pixels, 1.6, 'Test', 200, 21, 0.)
        self.s = Adjustments(stock='portra400', scanner='frontier', master_negative=True,
                             emulsion='auto', film_scale='35mm', grain=.72, interlayer=True)

    def test_one_native_scan_for_sizes_formats_and_proofs(self):
        frame, s = self.frame, self.s
        with patch.object(frame, '_render', wraps=frame._render) as draw:
            small = frame.photo(s, 320)
            full = frame.photo(s, 0, tiff=True)
            self.assertEqual(draw.call_count, 1)
            master = frame._master.pixels
            self.assertEqual(master.shape, frame.pixels.shape)
            self.assertFalse(master.flags.writeable)
            np.testing.assert_array_equal(small, encode(resize_linear(master, (320, 203)), False))
            np.testing.assert_array_equal(full, encode(master, True))
            other = frame.photo(s, 486, tiff=True)
            self.assertEqual(other.shape, (309, 486, 3))
            self.assertEqual(draw.call_count, 1)
            frame.photo(replace(s, exposure=.5), 320)
            self.assertEqual(draw.call_count, 2)
        direct = replace(s, master_negative=False)
        self.assertFalse(np.array_equal(small, frame.photo(direct, 320)))
        np.testing.assert_array_equal(full, frame.photo(direct, tiff=True))
        np.testing.assert_array_equal(small, frame.photo(replace(s, emulsion='full'), 320))

    def test_source_and_lighting_ownership(self):
        f, s = self.frame, self.s
        a = f.photo(s, 330)
        light = LocalLight.from_data(dict(masks=[dict(type='radial', ev=1.0)]))
        b = f.photo(s, 330, lighting=light)
        self.assertFalse(np.array_equal(a, b))
        flipped = replace(f, pixels=f.pixels[::-1])
        c = flipped.photo(s, 330, lighting=light)
        self.assertFalse(np.array_equal(b, c))
        np.testing.assert_array_equal(a, f.photo(s, 330))
        self.assertIs(f._master.source(), f)

    def test_nonfilm_and_quick_previews_never_build_a_master(self):
        f, s = self.frame, self.s
        for opts, settings in [({}, replace(s, strength=0.)), ({'preview': True}, s),
                               ({'before': True}, s), ({'detail': (.3,.6,61,55)}, s)]:
            np.testing.assert_array_equal(f.photo(settings, 330, **opts),
                                          f.photo(replace(settings, master_negative=False), 330, **opts))
            self.assertIsNone(f._master.pixels)

    def test_native_finish_and_detail(self):
        s = replace(self.s, leak_style='amber', leak_amount=40, scan_enabled=True,
                    highlight_color=70, scanner='minilab')
        for tiff in (False, True):
            full = self.frame.photo(s, tiff=tiff)
            direct = self.frame.photo(replace(s, master_negative=False), tiff=tiff)
            np.testing.assert_array_equal(full, direct)
            np.testing.assert_array_equal(full, self.frame.photo(s, tiff=tiff))
            crop = self.frame.photo(s, preview=True, detail=(.5, .5, 103, 105), tiff=tiff)
            np.testing.assert_allclose(crop, full[108:213, 201:304], rtol=0, atol=1)

    def test_render_proof_and_scanner_difference(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        source = folder / 'source.png'
        Image.fromarray((self.frame.pixels >> 8).astype('uint8')).save(source)
        lib = Library([source], folder, drop_folder=folder / 'saved')
        data = dict(id=lib.current, format='jpeg', edge=320, stock='portra400',
                    scanner='noritsu', scanner_amount=85, master_negative=True)
        proof = lib.process(data, True, render_proof=True)[0]
        self.assertFalse((folder / 'saved').exists())
        p = Path(lib.process(data, True)['path'])
        self.assertIn('Noritsu-Master', p.name)
        self.assertEqual(proof, p.read_bytes())
        result = lib.process(dict(data, format='tiff'), True)
        self.assertEqual(tifffile.imread(result['path']).shape, (203, 320, 3))
        for key, value in [('scanner', 'invalid'), ('scanner_amount', True),
                           ('master_negative', 1), ('master_negative', None)]:
            with self.assertRaises(ValueError):
                lib.process(dict(data, **{key:value}), True)
        frame = lib.frame
        s = Adjustments(scanner='noritsu', scanner_amount=85)
        a = frame.photo(s, 320, preview=True)
        b = frame.photo(Adjustments(), 320, preview=True)
        expected = np.minimum(255, np.abs(a.astype('i2')-b)*6).astype('u1')
        stream = BytesIO()
        jpeg(expected, stream, 95)
        self.assertEqual(lib.process(dict(data, difference='scanner'), False)[0], stream.getvalue())
