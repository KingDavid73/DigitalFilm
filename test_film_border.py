"""Geometry, edge-print and proof checks that need no test photographs."""
import unittest

import numpy as np

from film_border import add_border, frame_size
from imaging import display_rgb
from stocks import STOCKS


class FilmBorder(unittest.TestCase):
    def test_physical_dimensions(self):
        self.assertEqual(frame_size(720, 480, '35mm'), (760, 700))
        self.assertEqual(frame_size(480, 720, '35mm'), (700, 760))
        self.assertEqual(frame_size(1400, 1120, '120'), (1460, 1230))
        self.assertEqual(frame_size(1120, 1400, '120'), (1230, 1460))
        pixels = np.zeros((480, 720, 3), 'uint8')
        self.assertIs(add_border(pixels, 'none', None, 1), pixels)

    def test_keeps_every_picture_pixel(self):
        rng = np.random.default_rng(42)
        for fmt in ('35mm', '120'):
            for w, h in ((517, 291), (1, 1), (129, 317), (473, 473)):
                for dtype in (np.uint8, np.uint16):
                    image = rng.integers(0, np.iinfo(dtype).max, (h, w, 3), dtype=dtype)
                    before = image.copy()
                    out = add_border(image, fmt, None, 99)
                    width, height = frame_size(w, h, fmt)
                    x, y = (width - w) // 2, (height - h) // 2
                    self.assertEqual(out.shape, (height, width, 3))
                    self.assertEqual(out.dtype, dtype)
                    np.testing.assert_array_equal(out[y:-y, x:-x], before)
                    np.testing.assert_array_equal(image, before)

    def test_square_preview_retains_orientation(self):
        image = np.zeros((360, 360, 3), 'uint8')
        for fmt in ('35mm', '120'):
            normal = add_border(image, fmt, 'portra400', 10)
            rotated = add_border(image, fmt, 'portra400', 10, portrait=True)
            self.assertEqual(rotated.shape[1::-1], frame_size(360, 360, fmt, portrait=True))
            np.testing.assert_array_equal(rotated, np.rot90(normal, -1))

    def test_punches_and_print_can_be_distinguished(self):
        image = np.zeros((480, 720, 3), 'uint8')
        for stock in ('portra400', 'ir590aero'):
            frame = add_border(image, '35mm', stock, 1, False)
            for row in (68, -69):
                density = frame[row, :, 1]
                # Eight dark holes in a negative, clear holes on a transparency.
                inside = density < 10 if stock == 'portra400' else density > 210
                self.assertEqual(np.count_nonzero(np.diff(inside)), 16)
                self.assertAlmostEqual(inside.sum() / 8, 39.6, delta=3)  # Allow the polished rim.
            roll = add_border(image, '120', stock, 1, False)
            self.assertLess(roll[:20].max(), 65)
            self.assertGreater(roll[:20].min(), 5)

    def test_no_marks_when_disabled_and_frame_id_is_local(self):
        image = np.zeros((480, 720, 3), 'uint8')
        for fmt in ('35mm', '120'):
            clean = add_border(image, fmt, 'gold200', 1, False)
            np.testing.assert_array_equal(clean, add_border(image, fmt, 'gold200', 2, False))
            numbered = add_border(image, fmt, 'gold200', 1)
            other = add_border(image, fmt, 'gold200', 2)
            self.assertLess(clean.max(), 150)
            self.assertGreater(numbered.max(), 200)
            self.assertFalse(np.array_equal(numbered, other))
            np.testing.assert_array_equal(numbered[40:-40], clean[40:-40])

    def test_wide_preview_keeps_the_full_strip_pitch_count(self):
        for w, h in ((640, 400), (1280, 800)):
            image = np.zeros((h, w, 3), 'uint8')
            frame = add_border(image, '35mm', 'velvia50', 1, False)
            row = round(h * 3.405 / 24)
            self.assertEqual(np.count_nonzero(np.diff(frame[row, :, 0] > 140)), 18)

    def test_stock_print_and_color_management(self):
        image = np.zeros((200, 300, 3), 'uint8')
        prints = set()
        for key, stock in STOCKS.items():
            out = add_border(image, '35mm', key, 7)
            if stock.sensitivity.shape[0] == 1:
                self.assertEqual(np.ptp(out, axis=-1).max(), 0)
            prints.add(out[:17].tobytes())
        # Both RGB and 590 nm HIE represent the same film.
        self.assertGreaterEqual(len(prints), len(STOCKS) - 1)
        for key in ('hp5plus', 'portra400', 'ir590aero', None):
            srgb = add_border(image, '35mm', key, 7)
            romm = add_border(image.astype('uint16'), '35mm', key, 7)
            np.testing.assert_allclose(display_rgb(romm), srgb.astype(int), atol=1)


if __name__ == '__main__':
    unittest.main()
