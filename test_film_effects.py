"""End-to-end invariants for the optional film presentation panel."""
import io
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from export_sizes import PRESETS, plan
from film_border import frame_size
from film_effects import effect_settings, film_layout
from imaging import Frame, size_for
from portra import Adjustments
from sessions import _validate_edit


class FilmEffectsTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        photo = root / 'frame.png'
        Image.linear_gradient('L').resize((480, 320)).convert('RGB').save(photo)
        self.lib = Library([photo], root / 'scratch', preference=root / 'prefs.json')
        self.base = dict(id=self.lib.current, format='jpeg', stock='portra400')
        self.fx = dict(film_border='35mm', frame_number=23, leak_style='prism',
                       leak_seed=7, leak_side='left', roll_side='right', roll_cut=21)

    def test_input_and_saved_session_validation(self):
        for key, value in dict(film_border='645', border_labels=1, frame_number=100, leak_seed=True,
                               leak_style=[], leak_side=None, roll_side='none', roll_cut=1.5,
                               leak_width=float('nan'), leak_amount=-1, roll_finish='unknown').items():
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    self.lib.process(self.base | {key:value}, False)
                with self.assertRaises(ValueError):
                    _validate_edit({key:value})

    def test_legacy_defaults_before_and_difference(self):
        preview = lambda **changes: self.lib.process(self.base | changes, False)[0]
        self.assertEqual(preview(), preview(**effect_settings({})))
        self.assertEqual(preview(), preview(leak_style='ruby', leak_amount=0))
        self.assertEqual(preview(before=True), preview(before=True, **self.fx))
        self.assertEqual(preview(**self.fx), preview(**self.fx))
        for settings, altered in [({}, False), (dict(film_border='120'), False), (self.fx, True)]:
            diff = preview(**settings, difference='effects')
            with Image.open(io.BytesIO(diff)) as img:
                self.assertEqual(img.size, (480, 320))
                self.assertEqual(bool(img.getbbox()), altered)

    def test_fit_coordinates_detail_and_unframed_overlays(self):
        request = self.base | self.fx
        run = lambda **changes: self.lib.process(request | changes, False)
        fit, info = run()
        self.assertEqual(info['X-Photo-Rect'], '13 73 480 320')
        self.assertEqual(info['X-Output'], '506 x 466')
        self.assertEqual(info['X-Content'], '480 x 320')
        self.assertNotEqual(fit, run(border_labels=False)[0])
        self.assertEqual(run(content_only=True)[0], run(film_border='off')[0])
        self.assertEqual(run(view='detail')[0], run(view='detail', film_border='off')[0])
        self.assertEqual(run(base='clean')[0], run(base='clean', stock='trix400')[0])
        self.assertNotEqual(run(base='clean')[0], run(strength=0, grain=0)[0])

    def test_jpeg_framed_proof_matches_export_and_fixed_preset(self):
        request = self.base | self.fx | dict(preset='instagram45', roll_finish='blank',
                                            quality=87, intent='phone', amount=2)
        proof, mime, hdr = self.lib.process(request, True, render_proof=True)
        self.assertEqual(mime, 'image/jpeg')
        self.assertEqual(hdr['X-Output'], '1080 x 1350')
        self.assertEqual(proof, Path(self.lib.process(request, True)['path']).read_bytes())
        _, fit = self.lib.process(request, False)
        self.assertEqual(fit['X-Photo-Rect'], '300 515 480 320')

    def test_tiff_border_does_not_resample_or_cover_photo(self):
        request = self.base | self.fx | dict(format='tiff', angle=3, scan_enabled=True,
                                            crop=dict(x=.26, y=.06, w=.35, h=.87, ratio='free'))
        def save(border, edge=0):
            result = self.lib.process(request | dict(film_border=border, edge=edge), True)
            pixels = tifffile.imread(result['path'])
            self.assertEqual(pixels.dtype, np.uint16)
            self.assertEqual(pixels.shape, (result['height'], result['width'], 3))
            return pixels
        photo = save('off')
        h, w = photo.shape[:2]
        for border in ('35mm','120'):
            framed = save(border)
            fh, fw = framed.shape[:2]
            self.assertEqual((fw, fh), frame_size(w, h, border))
            y, x = (fh-h)//2, (fw-w)//2
            np.testing.assert_array_equal(framed[y:y+h, x:x+w], photo)

    def test_fit_full_custom_and_platform_bounds(self):
        for border in ('35mm', '120'):
            s = Adjustments(film_border=border)
            for w, h in ((8256,6192), (2401,3600), (5000,5001), (850,850), (2200,321), (27,19)):
                native = frame_size(w, h, border)
                full = film_layout(w, h, s, None)
                self.assertEqual((full.width, full.height), native)
                self.assertEqual(full.edge, max(w, h))
                for code in ('', *PRESETS):
                    layout = film_layout(w, h, s, None, 321, code)
                    image = size_for((h, w), layout.edge)
                    actual = frame_size(*image, border, portrait=h > w)
                    if code:
                        target = plan(code, *native)
                        expected = target.width, target.height
                    else:
                        expected = size_for(native[::-1], 321)
                    self.assertEqual((layout.width, layout.height), expected)
                    self.assertLessEqual(layout.edge, max(w, h))
                    self.assertTrue(all(v <= bound for v, bound in zip(actual, expected)))

    def test_band_and_native_detail_match_with_grain(self):
        pixels = np.random.default_rng(472).integers(1000,60000,(480,3500,3),dtype=np.uint16)
        frame = Frame(pixels, 1.7, 'Fog test', 100, 3, 0.)
        s = Adjustments(**self.fx, emulsion='auto', scan_enabled=True, film_scale='35mm')
        full = frame.photo(s, tiff=True)
        np.testing.assert_array_equal(full, frame.photo(replace(s, emulsion='full'), tiff=True))
        for x in (260, 2765):
            detail = frame.photo(s, tiff=True, preview=True, detail=(x/3500, 410/480, 270, 120))
            np.testing.assert_allclose(detail, full[350:470,x-135:x+135], rtol=0, atol=1)
