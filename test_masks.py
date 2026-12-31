"""Rotated masks, local tone/color, range previews and padded rendering."""
import unittest

import numpy as np

from local_light import LocalLight


def masks(*layers):
    return LocalLight.from_data({'masks': list(layers)})


def weights(layer, image):
    results = []
    masks(layer).apply(image.copy(), 0, 0, *image.shape[1::-1],
                       proof=(0, lambda x, y, area: results.append(area)))
    return results[0]


class MaskTests(unittest.TestCase):
    def setUp(self):
        self.photo = np.random.default_rng(71).uniform(.001, 1.4, (107, 189, 3)).astype('f')

    def test_validation_and_bypass(self):
        self.assertIsNone(masks())
        mask = dict(type='radial')
        for bad in [None, 3, {}, [None], [dict(type='polygon')], [mask] * 9]:
            with self.subTest(masks=bad), self.assertRaises(ValueError):
                LocalLight.from_data({'masks': bad})
        for key, value in [('rx', 0), ('ry', -1), ('angle', float('nan')), ('x1', float('inf')),
                           ('ev', True), ('outside', 3), ('enabled', 1), ('invert', 'yes'),
                           ('saturation', 101), ('warmth', None), ('feather', -1),
                           ('low', 101), ('softness', -1), ('high', 49)]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                masks(dict(mask, low=50) | {key: value})
        layer = masks(mask, dict(type='linear', enabled=False, ev=1, clarity=100, tint=70))
        out = self.photo.copy()
        layer.apply(out, 0, 0, *out.shape[1::-1])
        self.assertEqual(layer.padding(*out.shape[1::-1]), 0)
        np.testing.assert_array_equal(out, self.photo)

    def test_rotation_uses_pixels_and_preserves_old_radial(self):
        photo = np.ones((101, 201, 3), 'f')
        spec = dict(type='radial', rx=40/201, ry=10/101, feather=0, ev=2, outside=-2)
        mask = weights(dict(spec, angle=45), photo)
        self.assertEqual(mask[50+20, 100+20], 1.)
        self.assertEqual(mask[50+20, 100-20], 0.)
        vertical = weights(dict(spec, angle=90), photo)
        np.testing.assert_array_equal(vertical[50+40, 100], .5)
        np.testing.assert_array_equal(vertical[50, 100+10], .5)
        for feather in [0, 65, 100]:
            legacy = LocalLight.from_data(dict(subject_enabled=True, subject_ev=2, background_ev=-2,
                                               radius_x=spec['rx'], radius_y=spec['ry'], feather=feather))
            modern = masks(dict(spec, feather=feather))
            a, b = photo.copy(), photo.copy()
            legacy.apply(a, 0, 0, 201, 101)
            modern.apply(b, 0, 0, 201, 101)
            np.testing.assert_array_equal(a, b)

    def test_gradient_projection_feather_and_inversion(self):
        photo = np.ones((101, 201, 3), 'f')
        gradient = dict(type='linear', x1=90.5/201, x2=110.5/201, y1=40.5/101, y2=60.5/101)
        area = weights(gradient, photo)
        np.testing.assert_allclose(area[(40, 50, 60), (90, 100, 110)], [1., .5, 0.], atol=1e-6)
        self.assertEqual(area[40, 110], area[50, 100])
        np.testing.assert_array_equal(weights(dict(gradient, invert=True), photo), 1. - area)
        sharp = weights(dict(gradient, feather=0), photo)
        np.testing.assert_allclose(sharp[(45, 50, 55), (95, 100, 105)], [1., .5, 0.])
        self.assertFalse(weights(dict(type='linear', y2=.25), photo).any())

    def test_luma_limits_use_unmodified_light_and_apply_to_both_sides(self):
        ramp = np.repeat(np.array([0., .01, .18, .6, 1.3], 'f')[None, :, None], 3, axis=2)
        full = dict(type='radial', rx=1., ry=1., feather=0)
        narrow = dict(full, low=40, high=55, softness=0, ev=1, outside=-1)
        np.testing.assert_array_equal(weights(narrow, ramp), [[0., 0., 1., 0., 0.]])
        dark = dict(narrow, invert=True)
        np.testing.assert_allclose(masks(dark).apply(ramp.copy(), 0, 0, 5, 1), [[1., 1., .5, 1., 1.]])
        lift = dict(full, ev=2)
        for order in [(narrow, lift), (lift, narrow)]:
            gain = masks(*order).apply(ramp.copy(), 0, 0, 5, 1)
            np.testing.assert_array_equal(gain, [[4., 4., 8., 4., 4.]])
        mid = weights(dict(narrow, low=50, high=50, softness=10), ramp)[0, 2]
        self.assertGreater(mid, 0.)
        self.assertLess(mid, 1.)

    def test_local_tone_and_color_controls(self):
        base = dict(type='radial', rx=1., ry=1., feather=0)
        photo = np.full((1, 3, 3), .18, 'f')
        photo[0, 0] = .01
        photo[0, 2] = 1.5

        def apply(**options):
            out = photo.copy()
            masks(dict(base, **options)).apply(out, 0, 0, 3, 1)
            return out[0]

        c = apply(contrast=70)
        self.assertLess(c[0, 0], .01)
        self.assertGreater(c[2, 0], 1.5)
        np.testing.assert_array_equal(c[1], photo[0, 1])
        self.assertGreater(apply(shadows=50)[0, 0], .01)
        self.assertLess(apply(highlights=-50)[2, 0], 1.5)
        warm = apply(warmth=80)
        self.assertGreater(warm[1, 0], warm[1, 2])
        self.assertLess(apply(tint=50)[1, 1], .18)
        photo[0, 1] = (.4, .2, .1)
        np.testing.assert_allclose(np.ptp(apply(saturation=-100), axis=1), 0., atol=1e-7)
        self.assertGreater(np.ptp(apply(saturation=70)[1]), .3)

    def test_ir_gain_and_deferred_color(self):
        photo = self.photo.copy()
        light = masks(dict(type='radial', angle=32, ev=1, outside=-.5, warmth=80, tint=-38, saturation=26))
        deferred = {}
        gain = light.apply(photo, 0, 0, 189, 107, infrared=True, ir_color=deferred)
        np.testing.assert_array_equal(photo, self.photo * gain[..., None])
        corrected = light.finish_ir(photo.copy(), deferred)
        self.assertFalse(np.array_equal(corrected, photo))
        np.testing.assert_array_equal(corrected[0], photo[0])

    def test_masks_share_one_finite_clarity_field_and_match_padded_crops(self):
        spec = [dict(type='radial', x=.35, y=.4, angle=-31, clarity=80, high=74,
                     highlights=-24, contrast=8, warmth=32, ev=.35, outside=-.2),
                dict(type='linear', x1=.2, y1=.1, x2=.83, y2=.71, saturation=52,
                     tint=-24, invert=True, low=15, shadows=39, clarity=-10)]
        light = masks(*spec)
        photo = self.photo.copy()
        preview = []
        light.apply(photo, 0, 0, 189, 107, proof=(0, lambda x, y, a: preview.append(a)))
        alternative = self.photo.copy()
        masks(*reversed(spec)).apply(alternative, 0, 0, 189, 107)
        np.testing.assert_allclose(alternative, photo, atol=1e-6)
        pad = light.padding(189, 107)
        self.assertGreater(pad, 0)
        tile = self.photo[23-pad:75+pad, 52-pad:151+pad].copy()
        proof = []
        light.apply(tile, 52-pad, 23-pad, 189, 107, proof=(0, lambda *args: proof.append(args)))
        x, y, mask = proof[0]
        self.assertEqual((x, y), (52-pad, 23-pad))
        np.testing.assert_array_equal(mask, preview[0][y:75+pad, x:151+pad])
        np.testing.assert_allclose(tile[pad:-pad, pad:-pad], photo[23:75, 52:151], atol=1e-6)

    def test_recrop_and_custom_lens_gain(self):
        spec = dict(type='radial', rx=.27, ry=.20, angle=42, ev=1, x=.37, y=.35)
        full = self.photo.copy()
        masks(spec).apply(full, 0, 0, 189, 107)
        part = self.photo[21:62, 73:172].copy()
        layer = dict(spec, x=(spec['x']*189-73)/99, y=(spec['y']*107-21)/41,
                     rx=spec['rx']*189/99, ry=spec['ry']*107/41)
        self.assertLess(layer['x'], 0.)
        light = LocalLight.from_data(dict(vignette=2, masks=[layer]))
        light.apply(part, 0, 0, 99, 41, custom_gain=np.ones((41, 99), 'f'))
        np.testing.assert_allclose(part, full[21:62, 73:172], atol=2e-6)


if __name__ == '__main__':
    unittest.main()
