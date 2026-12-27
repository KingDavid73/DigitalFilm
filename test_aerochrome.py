"""Run with python -m unittest test_aerochrome. No sample photos required."""
from dataclasses import replace
import unittest

import numpy as np

from portra import Adjustments, render
from stocks import STOCKS


class TestAerochrome(unittest.TestCase):
    # Balanced, linear camera responses for several illuminations. Each
    # row uses a short patch to exercise the public rendering path.
    base = Adjustments(stock='ir590aero', grain=0., denoise=False)

    def patch(self, rgb, xe1=True, **settings):
        pixels = np.full((12, 12, 3), rgb, dtype='f')
        scan = render(pixels, replace(self.base, **settings), 0., 60.,
                      (0, 0), 7, xe1_ir=xe1)
        self.assertTrue(np.isfinite(scan).all())
        return scan[6, 6]

    def test_reds_and_sky(self):
        leaf = [.085, .127, .208]
        sky = [.14, .13, .10]
        colors = [self.patch(leaf, ir_filter=f) for f in ('15', '16', '21')]
        self.assertGreater(colors[0][2], colors[1][2])
        self.assertGreater(colors[1][2], colors[2][2])
        self.assertGreater(colors[1][0], 4 * colors[1][2])
        self.assertGreater(self.patch(sky, ir_filter='21')[1],
                           self.patch(sky, ir_filter='16')[1])
        self.assertGreater(self.patch(sky)[2], self.patch(sky)[0])
        # The bright neutral should stay close to gray.
        self.assertLess(np.ptp(self.patch([.7, .7, .7])), .055)

    def test_filter_is_local_to_this_profile(self):
        leaf = [.085, .127, .208]
        for key, stock in STOCKS.items():
            if stock.infrared:
                xe1 = key != 'ir590aero'
                for f in ('15', 'river', 'garden'):
                    np.testing.assert_array_equal(
                        self.patch(leaf, xe1=xe1, stock=key, ir_filter=f),
                        self.patch(leaf, xe1=xe1, stock=key, ir_filter='classic'))

    def test_reference_palettes(self):
        sky = [.14, .13, .10]
        orange = self.patch(sky)
        river = self.patch(sky, ir_filter='river')
        garden = self.patch(sky, ir_filter='garden')
        self.assertGreater(river[2], orange[2])
        self.assertGreater(river[2], river[1] * 1.45)
        self.assertGreater(garden[1], river[1])
        self.assertGreater(garden[1], garden[2] * .70)
        self.assertLess(np.ptp(self.patch([.7]*3, ir_filter='river')), .05)
        leaf = [.085, .127, .208]
        self.assertGreater(self.patch(leaf, ir_filter='garden')[0],
                           self.patch(leaf, ir_filter='river')[0])

    def test_clean_and_extremes(self):
        for f in ('15', '16', '21', 'classic', 'river', 'garden'):
            for p in ([0., 0., 0.], [.14, .24, .33], [1., 1., 1.]):
                np.testing.assert_allclose(self.patch(p, ir_filter=f, strength=0), p)
                self.patch(p, ir_filter=f, exposure=4., ir_gain=2.,
                           ir_separation=200., strength=3.)
                self.patch(p, ir_filter=f, exposure=-4., ir_gain=-2.,
                           ir_balance=-100., strength=.5)


if __name__ == '__main__':
    unittest.main()
