"""Sizing and margin tests that use the same rounding as the film renderer."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from export_sizes import PRESETS, plan
from imaging import Frame, size_for
from portra import Adjustments


class ExportSizeTests(unittest.TestCase):
    def test_plans_match_renderer(self):
        self.assertEqual(json.loads(json.dumps(PRESETS)), PRESETS)
        for code, info in PRESETS.items():
            self.assertTrue(info['label'] and info['note'])
            for w, h in [(8256, 6192), (6192, 8256), (4896, 3264), (3264, 4896),
                         (2048, 2048), (127, 53), (1, 1), (31053, 500), (10, 55011)]:
                with self.subTest(code=code, w=w, h=h):
                    p = plan(code, w, h)
                    self.assertLessEqual(p.edge, min(12000, max(w, h)))
                    self.assertEqual((p.image_width, p.image_height), size_for((h, w), p.edge))
                    self.assertLessEqual(p.image_width, min(w, p.width))
                    self.assertLessEqual(p.image_height, min(h, p.height))
                    if code == 'instagram':
                        self.assertTrue(320 <= p.width <= 1080)
                        self.assertTrue(.75 <= p.width / p.height <= 1.91)
        for bad in ('typo', None, []):
            with self.assertRaises(ValueError):
                plan(bad, 100, 100)

    def test_feed_width_and_limits(self):
        for w, h, expected in [
                (8256, 6192, (1080, 810, 1080, 810)),
                (6000, 3335, (1080, 600, 1080, 600)),
                (6192, 8256, (1080, 1440, 1080, 1440)),
                (4000, 5000, (1080, 1350, 1080, 1350)),
                (3264, 4896, (960, 1440, 1080, 1440)),
                (6000, 2000, (1080, 360, 1080, 566)),
                (900, 1200, (900, 1200, 900, 1200)),
                (200, 200, (200, 200, 320, 320))]:
            p = plan('instagram', w, h)
            self.assertEqual((p.image_width, p.image_height, p.width, p.height), expected)

    def test_edge_and_screen_presets(self):
        for code, expected in [('facebook', (2048, 1536)), ('flickr', (2048, 1536)),
                               ('flickrpro', (6144, 4608)), ('500px', (2731, 2048)),
                               ('tv4k', (2880, 2160))]:
            p = plan(code, 8256, 6192)
            self.assertFalse(p.padded)
            self.assertEqual((p.width, p.height), expected)
        self.assertEqual(plan('tv4k', 6192, 8256).width, 1620)
        self.assertEqual(plan('tv4k', 6000, 3000).edge, 3840)
        self.assertEqual(plan('500px', 18000, 1000).edge, 12000)

    def test_frames_and_previews(self):
        for code, expected in [('instagram45', (1080, 1350)), ('square', (1080, 1080)),
                               ('story', (1080, 1920)), ('pinterest', (1000, 1500))]:
            p = plan(code, 8256, 6192)
            self.assertEqual((p.width, p.height), expected)
            small = np.zeros((240, 320, 3), dtype='uint8')
            preview = p.preview(small)
            self.assertEqual(preview.shape, (round(320 * p.height / p.width), 320, 3))
            self.assertEqual(np.count_nonzero(preview == 0), small.size)
        p = plan('square', 1080, 1080)
        pixels = np.zeros((1080, 1080, 3), dtype='uint8')
        self.assertIs(p.apply(pixels), pixels)
        with self.assertRaises(ValueError):
            p.apply(pixels[1:])
        with self.assertRaises(ValueError):
            p.apply(pixels.astype('uint16'))

    def test_center_after_film_render(self):
        # Verify all original pixels survive, including the odd boundary rows.
        with TemporaryDirectory() as d:
            path = Path(d) / 'frame.png'
            Image.linear_gradient('L').resize((517, 433)).convert('RGB').save(path)
            frame = Frame.open(path)
            p = plan('story', 517, 433)
            rgb = frame.photo(Adjustments(), edge=p.edge)
            result = p.apply(rgb)
            self.assertEqual(result.shape, (1920, 1080, 3))
            np.testing.assert_array_equal(result[743:1176, 281:798], rgb)
            self.assertTrue(np.all(result[:743] == 32) and np.all(result[1176:] == 32))
            self.assertTrue(np.all(result[:, :281] == 32) and np.all(result[:, 798:] == 32))
