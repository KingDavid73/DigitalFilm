"""Local exposure in stops, radial geometry and global-coordinate rendering."""
from dataclasses import FrozenInstanceError, replace
import unittest

import numpy as np

from local_light import LocalLight


class LocalLightTests(unittest.TestCase):
    def test_disabled_and_validation(self):
        for data in [{}, {'vignette': 0}, {'subject_enabled': True},
                     {'subject_enabled': False, 'background_ev': 2, 'subject_ev': 1}]:
            self.assertIsNone(LocalLight.from_data(data))
        light = LocalLight.from_data(dict(stock='portra400', vignette=1))
        self.assertEqual((light.subject_x, light.subject_y, light.radius_x,
                          light.radius_y, light.feather), (.5, .5, .25, .35, 65))
        with self.assertRaises(FrozenInstanceError):
            light.subject_x = 0
        for key, value in [('subject_enabled', 1), ('subject_enabled', 'true'),
                           ('vignette', -2.01), ('vignette', 3.01), ('vignette', True),
                           ('radius_x', .0299), ('radius_y', 1.1), ('feather', -1),
                           ('feather', 100.1), ('subject_x', float('nan')),
                           ('subject_y', float('inf')), ('subject_ev', 2.1),
                           ('background_ev', -2.1), ('subject_ev', None)]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                LocalLight.from_data({key: value})

    def test_lens_falloff_and_inverse(self):
        image = np.ones((65, 129, 3), dtype='f')
        amount = 1.7
        gain = LocalLight.from_data(dict(vignette=amount, subject_ev=-2)).apply(
            image, 0, 0, 129, 65)
        np.testing.assert_array_equal(image[..., 0], gain)
        np.testing.assert_allclose(gain[::64, ::128], 2**amount, rtol=2e-7)
        self.assertEqual(gain[32, 64], 1.)
        self.assertTrue(np.all(np.diff(gain[32, 64:]) > 0))
        self.assertEqual(gain[32, 96], gain[64, 64])  # same pixel radius
        np.testing.assert_array_equal(gain, gain[::-1, ::-1])
        LocalLight.from_data(dict(vignette=-amount)).apply(image, 0, 0, 129, 65)
        np.testing.assert_allclose(image, 1., atol=1e-7)

    def test_vignette_keeps_original_center_for_off_axis_crop(self):
        width, height = 81, 57
        whole = np.ones((height, width, 3), dtype='f')
        cropped = np.ones((15, 31, 3), dtype='f')
        lens = LocalLight.from_data(dict(vignette=1.7))
        lens.apply(whole, 0, 0, width, height)
        light = replace(lens, lens_frame=(width, height, 47, 5, 31, 15))
        light.apply(cropped, 0, 0, 31, 15)
        np.testing.assert_array_equal(whole[5:20, 47:78], cropped)

    def test_subject_and_background_blend_in_stops(self):
        # Ellipse centered at pixel (70, 40), with radii of 40 and 16 pixels.
        data = dict(subject_enabled=True, subject_ev=2, background_ev=-2,
                    subject_x=70.5/160, subject_y=40.5/80, radius_x=.25, radius_y=.2)
        image = np.ones((80, 160, 3), dtype='f')
        values = LocalLight.from_data(dict(data, feather=50)).apply(image, 0, 0, 160, 80)
        for dx, dy, stops in [(0, 0, 2), (20, 0, 2), (30, 0, 0), (40, 0, -2),
                              (5, 30, -2), (0, -8, 2), (0, -12, 0), (0, -16, -2)]:
            self.assertEqual(values[40+dy, 70+dx], 2**stops)
        hard = LocalLight.from_data(dict(data, feather=0)).apply(image, 0, 0, 160, 80)
        np.testing.assert_array_equal(hard[40, 109:112], [4, 1, .25])
        np.testing.assert_array_equal(hard[55:58, 70], [4, 1, .25])
        uniform = np.ones_like(image)
        LocalLight.from_data(dict(data, subject_ev=-2)).apply(uniform, 0, 0, 160, 80)
        np.testing.assert_array_equal(uniform, .25)

    def test_band_alignment_color_and_range(self):
        original = np.random.default_rng(99).uniform(-.1, 1.5, (131, 239, 3)).astype('f')
        for feather in [0, 65, 100]:
            light = LocalLight.from_data(dict(subject_enabled=True, vignette=3,
                                              subject_x=.36, subject_y=.67, radius_x=.03,
                                              radius_y=.6, subject_ev=-2, background_ev=2,
                                              feather=feather))
            full = original.copy()
            gain = light.apply(full, 0, 0, 239, 131)
            np.testing.assert_array_equal(full, original * gain[..., None])
            self.assertGreater(full.max(), 1.)
            self.assertLess(full.min(), 0.)
            for x, y in [(0, 0), (59, 19), (77, 40), (145, 88)]:
                sample = np.s_[y:y+43, x:x+94]
                part = original[sample].copy()
                light.apply(part, x, y, 239, 131)
                np.testing.assert_array_equal(part, full[sample])

    def test_single_pixel_at_center(self):
        image = np.ones((1, 1, 3), dtype='f')
        light = LocalLight.from_data(dict(vignette=2, subject_enabled=True,
                                          feather=0, subject_ev=1))
        with np.errstate(all='raise'):
            light.apply(image, 0, 0, 1, 1)
        np.testing.assert_array_equal(image, 2.)
