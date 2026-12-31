"""Darkroom controls through the editor's preview and file export paths."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import tifffile

from app import Library, darkroom_settings
from imaging import jpeg
from portra import Adjustments


PRINT = dict(black_point=-15, white_point=9, print_toe=18, print_contrast=27,
             print_shoulder=31, print_fade=17)
FILM = dict(halation='custom', halo_amount=110, halo_radius=95, halo_threshold=1.25,
            halo_tint=72, bloom=55, diffusion=37, mono_filter='orange', filter_strength=78,
            filter_compensate=True, print_tone='warm', tone_amount=65)


class DarkroomTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'patches.png'
        y, x = np.indices((180, 320))
        pixels = np.stack([x % 256, y, 255 - y], axis=-1).astype('uint8')
        pixels[40:110, 120:180] = 255
        Image.fromarray(pixels).save(path)
        self.lib = Library([path], path.parent / 'scratch')
        self.data = dict(id=self.lib.current, stock='trix400', grain=0)

    def preview(self, **settings):
        return self.lib.process(dict(self.data, **settings), False)[0]

    def test_defaults_and_validation(self):
        self.assertEqual(Adjustments(**darkroom_settings({})), Adjustments())
        self.assertEqual(darkroom_settings({**FILM, **PRINT}), {**FILM, **PRINT})
        self.assertFalse(darkroom_settings(dict(filter_compensate=False))['filter_compensate'])
        for key, value in [('halation', 'yes'), ('mono_filter', 'pink'), ('print_tone', 'red'),
                           ('filter_compensate', 1), ('filter_strength', -1), ('tone_amount', 101),
                           ('halo_radius', 9), ('halo_amount', 201), ('halo_threshold', float('nan')),
                           ('halo_tint', False), ('bloom', .5), ('diffusion', -1), ('print_fade', -1),
                           ('print_toe', -101), ('print_contrast', 101), ('black_point', '1')]:
            with self.subTest(control=key), self.assertRaises(ValueError):
                self.preview(**{key: value})

    def test_tiff_and_jpeg_exports(self):
        edits = {**PRINT, **FILM}
        data = dict(self.data, **edits)
        path = self.lib.process(dict(data, format='tiff'), True)['path']
        with tifffile.TiffFile(path) as tif:
            page = tif.pages[0]
            self.assertEqual(page.dtype, np.uint16)
            expected = self.lib.frame.photo(Adjustments(stock='trix400', grain=0, **edits), tiff=True)
            np.testing.assert_array_equal(page.asarray(), expected)
            for label in ('halation custom 110% 95um +1.25EV tint 72%', 'bloom +55',
                          'diffusion +37', 'orange filter 78% compensated', 'warm tone 65%'):
                self.assertIn(label, page.description)
            for key, value in PRINT.items():
                self.assertIn(f'{key} {value:+d}', page.description)
        preview = self.preview(**edits)
        self.assertNotEqual(preview, self.preview())
        jpg = self.lib.process(dict(data, format='jpeg', quality=95), True)['path']
        self.assertEqual(Path(jpg).read_bytes(), preview)

    def test_before_and_clean(self):
        clean = self.preview(base='clean')
        printed = self.preview(base='clean', **PRINT)
        self.assertNotEqual(clean, printed)
        self.assertEqual(clean, self.preview(base='clean', before=True, **PRINT, **FILM))
        for mode in (dict(base='clean'), dict(strength=0), dict(before=True)):
            self.assertEqual(printed, self.preview(**mode, **PRINT, **FILM))

    def test_six_times_preview_only(self):
        edits = {**PRINT, **FILM}
        data = dict(self.data, **edits, format='jpeg')
        _, frame = self.lib.get_photo(self.lib.current)
        def photo(changes):
            settings = Adjustments(stock='trix400', grain=0, **{**edits, **changes})
            return frame.photo(settings, preview=True).astype('i2')
        edited = photo({})
        for group, change in [('glow', dict(halation='stock', bloom=0, diffusion=0)),
                              ('print', {key: 0 for key in PRINT}),
                              ('mono', dict(mono_filter='none', print_tone='neutral'))]:
            result = self.preview(**edits, difference=group)
            expected = BytesIO()
            delta = np.abs(edited - photo(change))
            self.assertGreater(int(delta.max()), 0)
            jpeg(np.clip(6 * delta, 0, 255).astype('uint8'), expected, 95)
            self.assertEqual(result, expected.getvalue())
        with self.assertRaises(ValueError):
            self.preview(difference='bogus')
        exported = self.lib.process(dict(data, difference='print'), True)
        self.assertEqual(Path(exported['path']).read_bytes(), self.preview(**edits))
        self.assertEqual(self.preview(**edits, before=True, difference='mono'),
                         self.preview(**edits, before=True))

    def test_camera_look_keeps_print_only(self):
        _, frame = self.lib.get_photo(self.lib.current)
        frame.is_raw = True
        self.data.update(sharpen=False, denoise=False)
        with patch('camera_look.fit_camera') as fit:
            fit.return_value.apply.side_effect = lambda rgb: rgb * .7
            camera = self.preview(base='camera', **PRINT)
            self.assertNotEqual(camera, self.preview(base='clean', **PRINT))
            self.assertEqual(camera, self.preview(base='camera', **PRINT, **FILM))
            fit.assert_called_once()
