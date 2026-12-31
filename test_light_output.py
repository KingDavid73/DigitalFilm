"""Exercise the new layers through the same Library calls as the editor."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from imaging import display_rgb
from local_light import LocalLight


class LightingOutputTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        path = self.root / 'photo.png'
        a = np.random.default_rng(90).integers(24, 210, (365, 480, 3), dtype='uint8')
        Image.fromarray(a).save(path)
        self.lib = Library([path], self.root / 'scratch', preference=self.root / 'prefs.json')
        self.edit = dict(id=self.lib.current, format='jpeg', angle=.7,
                         repairs=[dict(x=.32, y=.52, r=.07, kind='clone', sx=.55, sy=.57)],
                         studio=dict(style='softbox', amount=73, angle=22),
                         masks=[dict(type='linear', ev=-.25)],
                         brush=[dict(ev=.45, range='midtones', strokes=[
                             dict(points=[[.1, .3], [.3, .5], [.7, .6]], r=.13, flow=47)])])

    def test_direction_fill_spill_and_headroom(self):
        def gain(**kwargs):
            light = LocalLight.from_data(dict(studio=dict(amount=100, style='split', rim=0, **kwargs)))
            rgb = np.full((350, 520, 3), .18, dtype='f')
            return light.apply(rgb, 0, 0, 520, 350)
        left = gain(side='left', fill=0)
        self.assertGreater(left[157, 205], left[157, 315])
        self.assertLess(left[0, 0], 1.)
        np.testing.assert_allclose(gain(side='right', fill=0)[:, ::-1], left, atol=1e-6)
        self.assertGreater(gain(fill=95)[157, 315], left[157, 315])
        self.assertIsNone(LocalLight.from_data(dict(studio=dict(amount=0))))
        for invalid in [None, dict(rx=0), dict(side='north'), dict(amount=175), dict(command='open')]:
            with self.assertRaises(ValueError):
                LocalLight.from_data(dict(studio=invalid))

    def test_jpeg_proof_matches_export_without_saving(self):
        params = dict(self.edit, quality=81, intent='phone', amount=2, preset='square')
        proof, mime, hdr = self.lib.process(params, True, render_proof=True)
        self.assertEqual(mime, 'image/jpeg')
        self.assertEqual(hdr['X-Output'], '1080 x 1080')
        self.assertFalse((self.root / 'Developed').exists())
        saved = Path(self.lib.process(params, True)['path'])
        self.assertEqual(proof, saved.read_bytes())
        self.assertIn('-phone', saved.name)
        self.assertNotEqual(proof, self.lib.process(dict(params, amount=0), True, render_proof=True)[0])

    def test_tiff_display_conversion_density_and_virtual_copy(self):
        lib = self.lib
        key = lib.sessions.handle('virtual-copy', dict(id=lib.current))['current']
        params = dict(self.edit, id=key, format='tiff', intent='matte', long_inches=12,
                      distance_inches=30, amount=2)
        proof, mime, _ = lib.process(params, True, render_proof=True)
        self.assertEqual(mime, 'image/png')
        dest = Path(lib.process(params, True)['path'])
        self.assertIn('photo-copy-1-', dest.name)
        pixels = tifffile.imread(dest)
        self.assertEqual(pixels.dtype, np.uint16)
        with Image.open(io.BytesIO(proof)) as img, Image.open(dest) as saved:
            self.assertEqual(img.size, saved.size)
            self.assertEqual(round(max(img.size)/12), saved.info['dpi'][0])
            np.testing.assert_array_equal(np.array(img), display_rgb(pixels))

    def test_proof_overlays_and_repair_cache_switch(self):
        process = lambda **kwargs: self.lib.process({**self.edit, **kwargs}, False)
        original, headers = process()
        self.assertIn('X-Repair-Sources', headers)
        self.assertNotEqual(process(repairs=[])[0], original)
        self.assertEqual(process()[0], original)
        for group in ('studio','brush','repairs'):
            diff = process(difference=group)[0]
            self.assertGreater(np.asarray(Image.open(io.BytesIO(diff))).max(), 20)
        self.assertNotEqual(process(show_brush=0)[0], original)
        self.assertEqual(process()[0], original)
        _, headers = process(view='detail', x=0, y=0, detailWidth=142, detailHeight=105)
        self.assertEqual(headers['X-Detail-Rect'], '0 0 142 105')
        for bad in (dict(intent='screen2'), dict(amount=10), dict(long_inches=-2)):
            with self.assertRaises(ValueError):
                process(**bad)
