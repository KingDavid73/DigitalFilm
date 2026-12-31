"""End-to-end editor checks for color controls and preview-only diagnostics."""
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library, color_settings
from imaging import jpeg
from portra import Adjustments


EDITS = dict(highlight_color=86, grade_hues=[215, 40, 62], grade_amounts=[45, 27, 38],
             grade_strength=80, grade_balance=-11, grade_overlap=57,
             hsl=[[0, 0, 0]]*5 + [[-45, -60, 25]] + [[0, 0, 0]]*2)


def as_jpeg(pixels):
    output = BytesIO()
    jpeg(pixels, output, 95)
    return output.getvalue()


class ColorToolsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 'swatches.png'
        patches = np.array([[255, 10, 10], [0, 0, 208], [120]*3, [215, 130, 80]], 'uint8')
        Image.fromarray(np.repeat(np.tile(patches, (100, 1, 1)), 80, axis=1)).save(path)
        self.lib = Library([path], path.parent / 'scratch')
        self.data = dict(id=self.lib.current, base='clean', auto=False, exposure=.5, format='jpeg')

    def preview(self, **options):
        return self.lib.process(dict(self.data, **options), False)

    def test_defaults_and_validation(self):
        self.assertEqual(Adjustments(**color_settings({})), Adjustments())
        bad = [('highlight_color', -1), ('highlight_color', 101), ('grade_hues', [0, 360, 1]),
               ('grade_hues', 'red'), ('grade_amounts', [100, 20]), ('grade_amounts', [1, 2, False]),
               ('grade_balance', -101), ('grade_overlap', 101), ('grade_strength', float('nan')),
               ('hsl', None), ('hsl', [[0]*3]*9), ('hsl', [[0, 0]]*8), ('hsl', [[61, 0, 0]]*8),
               ('hsl', [[0, -.5, 0]]*8), ('hsl', [[0, 0, -101]]*8)]
        for key, value in bad:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.preview(**{key: value})
        self.assertIsNone(self.lib.frame)
        plain = self.preview()[0]
        self.assertEqual(plain, self.preview(**color_settings({}))[0])
        self.assertEqual(self.preview(before=True)[0], self.preview(**EDITS, before=True)[0])

    def test_picker_and_mask_use_the_pre_grade_sample(self):
        _, headers = self.preview(**EDITS, pick_color=True)
        token = headers['X-Color-Sample']
        for x, band in [(0., 0), (.375, 5), (.625, None), (1., 1)]:
            self.assertEqual(self.lib.pick_color(dict(token=token, x=x, y=1.)), dict(band=band))
        with self.assertRaises(ValueError):
            self.lib.pick_color(dict(token=token, x=-.02, y=.5))
        mask = self.preview(**EDITS, show_band=5)[0]
        self.assertEqual(mask, self.preview(show_band=5)[0])
        with Image.open(BytesIO(mask)) as image:
            np.testing.assert_allclose(np.asarray(image)[50, 40::80, 0], [0, 255, 0, 0], atol=1)
        with self.assertRaises(ValueError):
            self.lib.pick_color(dict(token=token, x=.375, y=.25))

    def test_high_warnings_follow_the_export_primaries(self):
        # The red patch exceeds 1 in linear sRGB but fits in ROMM.
        warned, headers = self.preview(check_highs=True, show_highs=True)
        self.assertEqual(json.loads(headers['X-Highs']), [8000, 0, 0, 8000, 32000])
        with Image.open(BytesIO(warned)) as image:
            np.testing.assert_allclose(np.asarray(image)[50, 40], [255, 0, 0], atol=2)
        for options in (dict(highlight_color=100), dict(format='tiff')):
            _, headers = self.preview(check_highs=True, **options)
            self.assertEqual(json.loads(headers['X-Highs']), [0, 0, 0, 0, 32000])

    def test_six_times_map_and_export_isolation(self):
        _, frame = self.lib.get_photo(self.lib.current)
        settings = Adjustments(strength=0., grain=0., auto=False, exposure=.5, **color_settings(EDITS))
        edited = frame.photo(settings, preview=True)
        for group, disabled in [('retention', dict(highlight_color=0)), ('grade', dict(grade_strength=0)),
                                ('mixer', dict(hsl=Adjustments.hsl))]:
            reference = frame.photo(replace(settings, **disabled), preview=True)
            delta = np.abs(edited.astype('i2') - reference)
            self.assertGreater(delta.max(), 0, group)
            expected = as_jpeg(np.minimum(6 * delta, 255).astype('uint8'))
            self.assertEqual(self.preview(**EDITS, difference=group)[0], expected, group)

        data = dict(self.data, **EDITS, difference='retention', show_band=1,
                    pick_color=True, check_highs=True, show_highs=True)
        jpeg_path = self.lib.process(data, True)['path']
        self.assertEqual(Path(jpeg_path).read_bytes(), as_jpeg(edited))
        tiff_path = self.lib.process(dict(data, format='tiff'), True)['path']
        with tifffile.TiffFile(tiff_path) as file:
            page = file.pages[0]
            np.testing.assert_array_equal(page.asarray(), frame.photo(settings, tiff=True))
            for tag in ('highlight color 86%', 'grade (215, 40, 62) (45, 27, 38)',
                        'balance -11 overlap 57 strength 80%', 'HSL ', '(-45, -60, 25)'):
                self.assertIn(tag, page.description)


if __name__ == '__main__':
    unittest.main()
