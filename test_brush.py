"""Regression checks for continuous, exposure-based landscape painting."""
from dataclasses import replace
import unittest

import numpy as np

from brush import brush_gain, parse_brush
from imaging import ColorPreview, Frame
from local_light import LocalLight
from portra import Adjustments


class BrushTests(unittest.TestCase):
    stroke = dict(points=[[.15, .5], [.85, .5]], r=.1, flow=50, feather=75)
    layer = dict(name='Light on ridge', ev=1, strokes=[stroke])

    def test_validation_and_budgets(self):
        self.assertEqual(hash(parse_brush([self.layer])), hash(parse_brush([dict(self.layer)])))
        for change in (dict(name=''), dict(name='x'*41), dict(name='line\n2'), dict(ev=3),
                       dict(ev=True), dict(range='light'), dict(enabled=1), dict(strokes=[{}]*301)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_brush([dict(self.layer, **change)])
        for key, val in [('r', 0), ('feather', -1), ('flow', 101), ('erase', 1),
                         ('flow', 0), ('points', []), ('points', [[0, 0]]*6001),
                         ('points', [[True, 0]]), ('points', [[1, float('nan')]])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                parse_brush([dict(strokes=[dict(self.stroke, **{key: val})])])
        for invalid in ([self.layer]*13, None, [None], [{'bad': 0}],
                        [dict(strokes=[self.stroke]*151)]*2,
                        [dict(strokes=[dict(self.stroke, points=[[0, 0]]*3001)])]*2):
            with self.assertRaises(ValueError):
                parse_brush(invalid)

    def field(self, strokes):
        rgb = np.full((101, 301, 3), .18, dtype='f')
        return brush_gain(parse_brush([dict(self.layer, strokes=strokes)]), rgb, 0, 0, 301, 101)

    def test_flow_does_not_depend_on_event_rate(self):
        out = self.field([self.stroke])
        repeated = dict(self.stroke, points=[[.15, .5], [.4, .5], [.85, .5], [.15, .5]])
        np.testing.assert_allclose(self.field([repeated]), out, atol=1e-6)
        np.testing.assert_allclose(out[50, 45:256], 2**.5, atol=1e-6)
        self.assertEqual(out[40, 150] < out[44, 150] < out[50, 150], True)
        self.assertEqual(out[38, 150], 1.)
        # One half-flow stroke builds to 50%, two to 75%.
        two = self.field([self.stroke]*2)
        self.assertAlmostEqual(float(two[50, 150]), 2**.75, places=6)
        erase = dict(self.stroke, points=[[.5, .5]], erase=True, flow=100)
        erased = self.field([self.stroke, erase])
        self.assertEqual(erased[50, 150], 1.)
        self.assertEqual(erased[50, 180], out[50, 180])
        np.testing.assert_array_equal(self.field([erase, self.stroke]), out)

    def test_tone_ranges_are_smooth_monotone_and_order_independent(self):
        rgb = np.repeat(np.geomspace(.001, 2., 501, dtype='f')[None, :, None], 3, axis=2)
        fill = dict(points=[[0, .5], [1, .5]], r=1, feather=0)
        layers = [dict(range=tones, ev=1., strokes=[fill])
                  for tones in ('shadows', 'midtones', 'highlights')]
        gains = []
        for layer in layers:
            def gain(ev):
                return brush_gain(parse_brush([dict(layer, ev=ev)]), rgb, 0, 0, 501, 1)
            gains.append(gain(1.))
            for ev in (-2., 2.):
                self.assertGreaterEqual(np.min(np.diff(rgb[..., 0]*gain(ev))), -2e-7)
        self.assertEqual(gains[0][0, 0], 2.)
        self.assertEqual(gains[2][0, -1], 2.)
        self.assertAlmostEqual(float(gains[1].max()), 2., places=4)
        for order in (layers, layers[::-1]):
            np.testing.assert_allclose(brush_gain(parse_brush(order), rgb, 0, 0, 501, 1), 2., atol=5e-7)

    def test_detail_bands_reproduce_global_feather_and_offscreen_strokes(self):
        rgb = np.random.default_rng(10).random((580, 960, 3), dtype='f')
        original = rgb.copy()
        large = dict(points=[[-.25, .9], [.35, .4], [.55, .73], [.81, 1.02]], r=.47)
        layers = parse_brush([dict(self.layer, strokes=[self.stroke, large], range='midtones'),
                              dict(ev=-.55, strokes=[dict(large, feather=2, r=.01)])])
        for infrared in (False, True):
            full = brush_gain(layers, rgb, 0, 0, 960, 580, infrared)
            for y in range(0, 580, 119):
                tile = rgb[y:y+119, 75:752]
                band = brush_gain(layers, tile, 75, y, 960, 580, infrared)
                np.testing.assert_array_equal(band, full[y:y+119, 75:752])
        np.testing.assert_array_equal(rgb, original)

    def test_render_and_proof_keep_disabled_layer_editable(self):
        photo = Frame(np.full((180, 320, 3), 12000, dtype='uint16'), 1., 'test', 100, 42, 0.)
        lighting = LocalLight.from_data(dict(brush=[self.layer]))
        settings = Adjustments(strength=0, grain=0)
        base = photo.photo(settings)
        out = photo.photo(settings, lighting=lighting)
        self.assertTrue(np.all(out[90, 160] > base[90, 160]))
        disabled = replace(lighting, brush=(replace(lighting.brush[0], enabled=False),))
        proof = ColorPreview(mask_index=-1)
        off = photo.photo(settings, lighting=disabled, preview=True, color_preview=proof)
        np.testing.assert_array_equal(base, off)
        self.assertAlmostEqual(float(proof.mask[90, 160]), .5)
        self.assertEqual(proof.mask[0, 0], 0.)
