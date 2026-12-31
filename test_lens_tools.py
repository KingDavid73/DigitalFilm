"""Coverage for opt-in lens corrections and the independent crop vignette."""
import unittest
from dataclasses import replace

import numpy as np

from corrections import LUMA
from lens_tools import LensTools


class LensToolTests(unittest.TestCase):
    def test_validation_and_legacy_bypass(self):
        for data in [{}, {'vignette': 1.5}, {'vignette': -.5, 'vignette_protect': 30},
                     {'post_midpoint': 12, 'vignette_feather': 45, 'vignette_roundness': 80}]:
            self.assertIsNone(LensTools.from_data(data))
        for key, value in [('glare', True), ('defringe_green', None), ('defringe_purple', -1),
                           ('vignette_roundness', -101), ('vignette_midpoint', 3.5),
                           ('vignette_protect', 120), ('post_roundness', 101),
                           ('post_vignette', 2.1), ('post_feather', float('nan'))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                LensTools.from_data({key: value})
        lens = LensTools.from_data(dict(vignette=1, glare=60))
        self.assertFalse(lens.custom_vignette)
        self.assertIsNone(lens.gain(0, 0, 12, 13, 12, 13))
        self.assertEqual(lens.padding(640, 480), 0)

    def test_shapes_corner_protection_and_optical_center(self):
        def gain(**kwargs):
            return LensTools(vignette=2, **kwargs).gain(0, 0, 161, 81, 161, 81)
        self.assertLess(gain(vignette_midpoint=75)[40, 120],
                        gain(vignette_midpoint=25)[40, 120])
        # Frame shape reaches an equal amount along every outside edge.
        frame = gain(vignette_roundness=-100)
        np.testing.assert_allclose(frame[:, 0], 4., atol=1e-6)
        np.testing.assert_allclose(frame[0], 4., atol=1e-6)
        circle = gain(vignette_roundness=100)
        self.assertEqual(circle[40, 120], circle[0, 80])
        self.assertGreater(circle[40, 120], 3.99)
        protected = gain(vignette_protect=100)
        self.assertAlmostEqual(protected[0, 0], 2., places=6)
        for feather in [0, 50, 100]:
            shape = gain(vignette_feather=feather, vignette_midpoint=65, vignette_roundness=-33)
            self.assertEqual(shape[40, 80], 1.)
            self.assertTrue(np.all(np.diff(shape[40, 80:]) >= 0))
            np.testing.assert_array_equal(shape[::-1, ::-1], shape)
        self.assertEqual(LensTools(vignette=2, vignette_protect=100).gain(0, 0, 1, 1, 1, 1)[0, 0], 1.)

    def test_off_axis_crop_and_split_band(self):
        lens = LensTools.from_data(dict(vignette=1.2, vignette_roundness=-25, vignette_midpoint=42,
                                        vignette_feather=60, post_vignette=-1.2, post_midpoint=68))
        full = lens.gain(0, 0, 253, 135, 253, 135)
        cropped = lens.gain(0, 0, 107, 55, 107, 55, (253, 135, 100, 30, 107, 55))
        np.testing.assert_array_equal(cropped, full[30:85, 100:207])
        self.assertGreater(cropped[27, 53], 1.)
        post = np.ones((55, 107, 3), dtype='f')
        lens.finish(post, 0, 0, 107, 55)
        self.assertEqual(post[27, 53, 0], 1.)
        self.assertAlmostEqual(float(post[0, 0, 0]), 2**-1.2, places=6)
        part = np.ones((19, 31, 3), dtype='f')
        lens.finish(part, 65, 3, 107, 55)
        np.testing.assert_array_equal(post[3:22, 65:96], part)

    def test_rejects_broad_colors_and_flat_regions(self):
        lens = LensTools(defringe_purple=100, defringe_green=100)
        for color in [[.7, .1, .7], [.15, .7, .2]]:
            data = np.ones((60, 80, 3), dtype='f')
            data[:, :40] = color
            # A thin colored line on white without a luminance transition.
            data[:, 60] = color
            out = data.copy()
            lens.apply(out, 0, 0, 80, 60)
            np.testing.assert_array_equal(data, out)

    def test_fringe_selectivity_and_ir_bypass(self):
        for key, color in [('defringe_purple', [.72, .1, .7]),
                           ('defringe_green', [.12, .7, .18])]:
            lens = LensTools.from_data({key: 100})
            data = np.ones((35, 81, 3), dtype='f')
            data[:, :40] = .03
            data[:, 40] = color
            out = data.copy()
            lens.apply(out, 0, 0, 81, 35)
            self.assertLess(np.ptp(out[17, 40]), 1e-6)
            np.testing.assert_allclose(out @ LUMA, data @ LUMA, atol=1e-6)
            np.testing.assert_array_equal(data[:, :40], out[:, :40])
            other = 'defringe_green' if key == 'defringe_purple' else 'defringe_purple'
            unchanged = data.copy()
            LensTools.from_data({other: 100}).apply(unchanged, 0, 0, 81, 35)
            replace(lens, glare=80).apply(unchanged, 0, 0, 81, 35, infrared=True)
            np.testing.assert_array_equal(data, unchanged)

    def test_glare_keeps_speculars_and_black(self):
        values = np.linspace(0, 1.2, 1001, dtype='f')
        data = np.repeat(values[None, :, None], 3, axis=2)
        lens = LensTools(glare=100)
        lens.apply(data, 0, 0, 1001, 1)
        np.testing.assert_array_equal(data[0, 710:, 0], values[710:])
        self.assertEqual(data[0, 0, 0], 0.)
        self.assertLess(data[0, 50, 0], values[50])
        self.assertTrue(np.all(np.diff(data[0, :, 0]) > 0))
        np.testing.assert_array_equal(data[0, :, 1], data[0, :, 0])

    def test_defringe_padding_is_sufficient_for_detail_crop(self):
        source = np.random.default_rng(83).uniform(-.1, 1.2, (101, 147, 3)).astype('f')
        lens = LensTools(defringe_purple=80, defringe_green=75, glare=35)
        pad = lens.padding(8256, 6192)
        whole = source.copy()
        lens.apply(whole, 800, 400, 8256, 6192)
        detail = source[25-pad:80+pad, 37-pad:115+pad].copy()
        lens.apply(detail, 837-pad, 425-pad, 8256, 6192)
        np.testing.assert_allclose(whole[25:80, 37:115], detail[pad:-pad, pad:-pad], atol=1.e-6)


if __name__ == '__main__':
    unittest.main()
