"""Color retention at the JPEG and TIFF boundaries and on real render bands."""
from dataclasses import replace
import unittest

import numpy as np

from highlight_color import retain_highlights
from imaging import Frame, SRGB_TO_ROMM, encode
from portra import Adjustments


class HighlightColorTests(unittest.TestCase):
    def setUp(self):
        self.full = Adjustments(highlight_color=100)

    def test_bypass_and_neutral_protection(self):
        gray = np.linspace(-.05, 3., 1025, dtype='f')
        grays = np.repeat(gray[:, None], 3, axis=1)
        dark = np.array([[.12, .42, .02], [.5, .02, -.1], [.36, .11, .09],
                         [1., .99, .98], [1.9, 1.89, 1.87]], dtype='f')
        rgb = np.vstack([grays, dark, [[1.25, .13, .08]]]).astype('f')
        rgb.flags.writeable = False
        for matrix in (None, SRGB_TO_ROMM):
            self.assertIs(retain_highlights(rgb, Adjustments(), matrix), rgb)
            out = retain_highlights(rgb, self.full, matrix)
            self.assertEqual(out.dtype, np.float32)
            np.testing.assert_array_equal(out[:-1], rgb[:-1])
            self.assertFalse(np.array_equal(out[-1], rgb[-1]))

    def test_exposure_order_and_hue(self):
        # The first two channels would clip to identical code values
        # in parts of the ramp. Keep the relative differences intact.
        colors = np.array([[1., .76, .03], [.035, 1., .32], [.18, .017, 1.]], 'f')
        x = np.linspace(.55, 4., 2049, dtype='f')[:, None, None] * colors
        for amount in (30, 65, 100):
            y = retain_highlights(x, replace(self.full, highlight_color=amount))
            self.assertGreaterEqual(np.diff(y, axis=0).min(), -1e-6)
            def direction(rgb):
                return ((rgb - rgb.min(axis=-1, keepdims=True))
                        / np.ptp(rgb, axis=-1, keepdims=True))
            np.testing.assert_allclose(direction(x), direction(y), atol=2e-6)
        self.assertLessEqual(y.max(), 1.)
        self.assertGreater(y.min(), 0.)
        for tiff in (True, False):
            neon = np.array([[1.25, .21, .12], [1.85, .21, .12]], 'f')
            if tiff:
                neon = neon @ np.linalg.inv(SRGB_TO_ROMM).T
            original = encode(neon, tiff)
            self.assertEqual(*original[:, 0])
            y = retain_highlights(neon, self.full, SRGB_TO_ROMM if tiff else None)
            self.assertLess(*encode(y, tiff)[:, 0])

    def test_output_primaries_and_stock_response(self):
        # Red is over white in sRGB but below the shoulder in ROMM.
        patch = np.array([[1.04, .01, .01]], 'f')
        np.testing.assert_array_equal(retain_highlights(patch, self.full, SRGB_TO_ROMM), patch)
        negative = retain_highlights(patch, self.full)
        clean = retain_highlights(patch, replace(self.full, strength=0.))
        slide = retain_highlights(patch, replace(self.full, stock='velvia50'))
        self.assertLess(negative[0, 0], clean[0, 0])
        self.assertLess(clean[0, 0], slide[0, 0])
        self.assertLess(slide[0, 0], 1.)
        half = retain_highlights(patch, replace(self.full, highlight_color=50))
        np.testing.assert_allclose(half, (negative + patch) * .5, atol=1e-7)
        bright = np.array([[1.2, -.25, .33], [.6, 1.25, -.12], [-.08, .15, 4.]], 'f')
        for matrix in (None, SRGB_TO_ROMM):
            x = bright if matrix is None else bright @ np.linalg.inv(matrix).T
            out = retain_highlights(x, self.full, matrix)
            target = out if matrix is None else out @ matrix.T
            self.assertTrue(np.all((target >= 0) & (target < 1)))

    def test_native_preview_export_and_band_seam(self):
        pixels = np.random.default_rng(13).integers(0, 65000, (1120, 112, 3), dtype='uint16')
        frame = Frame(pixels, 2., 'test', 100, 42, 0.)
        opts = replace(self.full, emulsion='auto', film_scale='35mm', crossover=100)
        view = dict(preview=True, detail=(.5, 1024/1120, 80, 64))
        for tiff in (False, True):
            full = frame.photo(opts, tiff=tiff)
            np.testing.assert_array_equal(full, frame.photo(replace(opts, emulsion='full'), tiff=tiff))
            detail = frame.photo(opts, **view, tiff=tiff)
            np.testing.assert_allclose(detail, full[992:1056, 16:96], atol=1, rtol=0)
            off = frame.photo(replace(opts, highlight_color=0), **view, tiff=tiff)
            self.assertFalse(np.array_equal(detail, off))


if __name__ == '__main__':
    unittest.main()
