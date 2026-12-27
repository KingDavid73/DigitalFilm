"""Regression tests for scan grain. No sample photos required."""
from dataclasses import replace
import unittest

import numpy as np

from imaging import Frame
from portra import Adjustments
from scan_grain import apply_scan_grain


class TestScanGrain(unittest.TestCase):
    base = Adjustments(scan_enabled=True)

    def field(self, xy=(0, 0), shape=(267, 332), mono=False, **kwargs):
        img = np.full((*shape, 3), .22, dtype='f')
        apply_scan_grain(img, xy, 14, replace(self.base, **kwargs), 4896, mono=mono)
        return img

    def test_deterministic_and_seamless(self):
        for size in (40, 100, 250):
            full = self.field(scan_size=size)
            window = self.field((201, 171), (96, 131), scan_size=size)
            np.testing.assert_array_equal(full[171:, 201:], window)
        np.testing.assert_array_equal(full, self.field(scan_size=250))
        other = self.field(scan_size=250, scan_seed=9999)
        self.assertLess(abs(np.corrcoef(full.ravel(), other.ravel())[0, 1]), .06)

    def test_size_and_amount(self):
        def correlation(img):
            return np.corrcoef(img[:, :-1, 1].ravel(), img[:, 1:, 1].ravel())[0, 1]
        small = self.field(scan_size=45)
        large = self.field(scan_size=240)
        self.assertGreater(correlation(large), correlation(small) + .45)
        self.assertAlmostEqual(small.std() / large.std(), 1., delta=.05)
        self.assertAlmostEqual(self.field().std() / self.field(scan_amount=50).std(),
                               2., delta=.03)

    def test_roughness(self):
        def tail_weight(rough):
            img = self.field(scan_roughness=rough)[..., 0]
            return np.mean(((img - img.mean()) / img.std()) ** 4)
        self.assertGreater(tail_weight(100), tail_weight(0) + 1.)

    def test_color_and_extremes(self):
        mono = self.field(mono=True, scan_color=100)
        np.testing.assert_array_equal(mono, self.field(scan_color=0))
        np.testing.assert_array_equal(mono[..., 0], mono[..., 2])
        self.assertGreater(np.max(np.ptp(self.field(), axis=2)), .001)
        for rgb in ((0, 0, 0), (1, 1, 1), (-.1, 0, 1.05)):
            img = np.full((23, 27, 3), rgb, dtype='f')
            original = img.copy()
            apply_scan_grain(img, (0, 0), 42, replace(self.base, scan_amount=200), 1000)
            np.testing.assert_array_equal(img, original)

    def test_clean_before_and_zero_amount(self):
        frame = Frame(np.full((200, 320, 3), 20000, np.uint16), 1., 'test', 100, 101, 0.)
        plain = Adjustments(strength=0., grain=0.)
        textured = replace(plain, scan_enabled=True)
        self.assertFalse(plain.scan_enabled)
        for tiff in (True, False):
            flat = frame.photo(plain, tiff=tiff)
            np.testing.assert_array_equal(flat, frame.photo(textured, tiff=tiff, before=True))
            no_grain = frame.photo(replace(textured, scan_amount=0), tiff=tiff)
            np.testing.assert_array_equal(flat, no_grain)
            full = frame.photo(textured, tiff=tiff)
            self.assertFalse(np.array_equal(flat, full))
            crop = frame.photo(textured, tiff=tiff, detail=(.5, .5, 120, 60))
            np.testing.assert_array_equal(full[70:130, 100:220], crop)

    def test_monochrome_keeps_neutral_grain(self):
        frame = Frame(np.full((144, 260, 3), 18000, np.uint16), 1., 'test', 100, 12, 0.)
        for cfg in (replace(self.base, saturation=-100), replace(self.base, stock='hp5plus')):
            np.testing.assert_array_equal(frame.photo(replace(cfg, scan_color=100)),
                                          frame.photo(replace(cfg, scan_color=0)))


if __name__ == '__main__':
    unittest.main()
