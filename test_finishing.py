"""End-to-end checks for local adjustments and finishing, including diagnostics."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from imaging import jpeg
from lens_tools import LensTools
from local_light import LocalLight
from portra import Adjustments
from print_curve import apply_print, parse_points, preview_curve


POINTS = [[0, 11], [72, 53], [125, 137], [211, 220], [255, 251]]
MASKS = [
    dict(type='radial', angle=36, rx=.25, ry=.12, ev=.45, outside=-.2, low=10,
         high=78, softness=20, contrast=37, clarity=26, shadows=21, tint=-5),
    dict(type='linear', x1=.18, y1=.08, x2=.7, y2=.83, ev=-.75, saturation=17, warmth=22)
]
LENS = dict(vignette=.7, vignette_midpoint=36, defringe_purple=26, defringe_green=70,
            glare=20, post_vignette=-.38, post_midpoint=60)


def encoded(image):
    buffer = BytesIO()
    jpeg(image, buffer, 95)
    return buffer.getvalue()


class CurveTests(unittest.TestCase):
    def test_invalid_curves_and_exact_bypass(self):
        for invalid in (None, 'bad', [None], [[0, True], [255, 255]], [[1, 2], [255, 255]],
                        [[0, 50], [128, 10], [255, 255]], [[0, 0], [0, 5], [255, 255]],
                        [[0, 0], [255, 255.5]], [[0, 0], [254, 255]], [[0, 0]] * 13):
            with self.subTest(points=invalid), self.assertRaises(ValueError):
                parse_points(invalid)
        rgb = np.random.default_rng(0).uniform(-.2, 1.5, (4, 64, 3)).astype('f')
        controls = Adjustments(tone_curve=parse_points([[0, 0], [84, 84], [255, 255]]))
        self.assertIs(apply_print(rgb, controls), rgb)

    def test_order_endpoints_and_extended_values(self):
        gray = np.linspace(0, 1.4, 28001, dtype='f')
        ramp = np.repeat(gray[:, None], 3, axis=1)
        s = Adjustments(tone_curve=parse_points(POINTS))
        result = apply_print(ramp, s)
        self.assertEqual(result.dtype, np.float32)
        self.assertTrue(np.all(np.diff(result[:, 0]) >= 0))
        np.testing.assert_array_equal(result[:, 0], result[:, 2])
        np.testing.assert_allclose(result[[0, 20000], 0], np.square(np.array([11,251])/255.), atol=1.e-6)
        self.assertGreater(result[-1, 0], 1.)
        self.assertEqual(len(preview_curve(s).split()), 65)


class LocalRenderTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        file = Path(directory.name) / 'test.png'
        y, x = np.indices((128, 324))
        pixels = np.stack([x % 256, y+55, 255-y], axis=2).astype('uint8')
        pixels[:, :10] = 0
        Image.fromarray(pixels).save(file)
        self.lib = Library([file], file.parent / 'scratch')
        self.data = dict(id=self.lib.current, base='clean', auto=False, format='jpeg')
        self.edit = dict(self.data, **LENS, masks=MASKS, tone_curve=POINTS)

    def test_overlays_are_preview_only(self):
        edited = self.lib.process(self.edit, False)[0]
        before = self.lib.process(dict(self.edit, before=True), False)[0]
        self.assertEqual(before, self.lib.process(self.data, False)[0])
        warnings = dict(show_mask=0, check_lows=True, show_lows=True, check_highs=True)
        overlay, headers = self.lib.process(dict(self.edit, **warnings), False)
        self.assertNotEqual(edited, overlay)
        self.assertEqual(json.loads(headers['X-Lows'])[-1], 128*324)
        _, raw_headers = self.lib.process(dict(self.data, check_lows=True), False)
        self.assertGreaterEqual(json.loads(raw_headers['X-Lows'])[3], 128*10)
        with self.assertRaises(ValueError):
            self.lib.process(dict(self.edit, show_mask=2), False)
        extras = dict(**warnings, difference='mask', diff_mask=1)
        file = self.lib.process(dict(self.edit, **extras), True)['path']
        self.assertEqual(Path(file).read_bytes(), edited)
        file = self.lib.process(dict(self.edit, **extras, format='tiff'), True)['path']
        controls = Adjustments(auto=False, strength=0., grain=0., tone_curve=parse_points(POINTS))
        expected = self.lib.frame.photo(controls, tiff=True, lighting=LocalLight.from_data(self.edit),
                                        lens=LensTools.from_data(self.edit))
        np.testing.assert_array_equal(tifffile.imread(file), expected)

    def test_differences_only_remove_one_group(self):
        _, frame = self.lib.get_photo(self.lib.current)
        controls = Adjustments(auto=False, strength=0., grain=0., tone_curve=parse_points(POINTS))

        def render(data):
            return frame.photo(controls, preview=True, lighting=LocalLight.from_data(data),
                               lens=LensTools.from_data(data))

        full = render(self.edit)
        for group, data in [('lens', dict(self.data, masks=MASKS)), ('mask', dict(self.edit, masks=MASKS[1:]))]:
            with self.subTest(group=group):
                delta = np.abs(full.astype('i2') - render(data))
                self.assertGreater(delta.max(), 0)
                expected = encoded(np.minimum(255, 6*delta).astype('uint8'))
                actual = self.lib.process(dict(self.edit, difference=group, diff_mask=0), False)[0]
                self.assertEqual(actual, expected)


if __name__ == '__main__':
    unittest.main()
