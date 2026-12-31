"""Color wheels, mixer isolation and renderer integration."""
from dataclasses import replace
import unittest

import numpy as np

from color_grade import apply_color, band_mask, pick_band
from imaging import Frame
from infrared import IRCalibration
from portra import Adjustments


SWATCHES = np.array([[1., 0., 0.], [1., .214, 0.], [1., 1., 0.], [0., 1., 0.],
                     [0., 1., 1.], [0., 0., 1.], [.214, 0., 1.], [1., 0., 1.]], 'f')


def mixer(index, hue=0, saturation=0, lightness=0):
    hsl = list(Adjustments().hsl)
    hsl[index] = (hue, saturation, lightness)
    return Adjustments(hsl=tuple(hsl))


class ColorGradeTests(unittest.TestCase):
    def test_bypass_and_headroom(self):
        random = np.random.default_rng(18).uniform(-.15, 1.4, (30, 81, 3)).astype('f')
        source = random.copy()
        random.flags.writeable = False
        self.assertIs(apply_color(random, Adjustments()), random)
        wheels = Adjustments(grade_strength=0, grade_amounts=(100, 80, 30))
        self.assertIs(apply_color(random, wheels), random)
        extreme = replace(wheels, grade_strength=100, hsl=((60, 100, 100),)*8)
        with np.errstate(divide='raise', invalid='raise'):
            out = apply_color(random, extreme)
        self.assertTrue(np.isfinite(out).all())
        self.assertEqual(out.dtype, np.float32)
        self.assertLess(out.min(), 0.)
        self.assertGreater(out.max(), 1.)
        np.testing.assert_array_equal(random, source)

    def test_picker_and_neutral_protection(self):
        chart = SWATCHES.reshape(2, 4, 3)
        for i, swatch in enumerate(SWATCHES):
            self.assertEqual(pick_band(np.tile(swatch, (5, 5, 1))), i)
            mask = band_mask(chart, i)
            self.assertEqual(mask.shape, chart.shape[:2])
            np.testing.assert_allclose(mask.ravel(), np.eye(8)[i], atol=1e-6)
            muted = apply_color(chart, mixer(i, saturation=-100)).reshape(-1, 3)
            self.assertLess(np.ptp(muted[i]), 2e-6)
            np.testing.assert_array_equal(np.delete(muted, i, 0), np.delete(SWATCHES, i, 0))
        gray = np.full((7, 7, 3), .35, dtype='f')
        gray[:, :, 1] += .0002
        self.assertIsNone(pick_band(gray))
        np.testing.assert_array_equal(apply_color(gray, Adjustments(hsl=((60, 100, 100),)*8)), gray)
        gray[1:-1, 1:-1] = SWATCHES[4]
        self.assertEqual(pick_band(gray), 4)

    def test_cyan_sky_red_paint_and_skin(self):
        patches = np.array([[.02, .2, .60], [.90, .12, .04], [.55, .30, .20]], 'f')
        self.assertEqual([pick_band(row[None, None]) for row in patches], [5, 0, 1])
        out = apply_color(patches, mixer(5, hue=-40))
        self.assertGreater(out[0, 1], patches[0, 1])
        self.assertLess(out[0, 2], patches[0, 2])
        np.testing.assert_array_equal(out[1:], patches[1:])
        for sign in (-1, 1):
            skin = apply_color(patches, mixer(1, lightness=sign*55))[2]
            self.assertTrue(np.all(sign * (skin - patches[2]) > 0.))

    def test_continuous_hue_and_band_weights(self):
        # A smooth chromatic ring crossing red and the atan2 branch cut.
        phase = np.linspace(0., 2*np.pi, 8193)[:, None]
        rgb = (.4 + .35*np.cos(phase + np.array([0., -2*np.pi/3, 2*np.pi/3]))).astype('f')
        masks = np.stack([band_mask(rgb, i) for i in range(8)], -1)
        np.testing.assert_allclose(masks.sum(axis=-1), 1., atol=2e-6)
        self.assertTrue(np.all((masks >= 0.) & (masks <= 1.)))
        edits = Adjustments(hsl=((32, 40, 20), (-32, -40, -20))*4)
        result = apply_color(rgb, edits)
        np.testing.assert_allclose(result[0], result[-1], atol=1e-6)
        self.assertLess(np.max(np.abs(np.diff(result, axis=0))), .014)

    def test_three_way_balance_overlap_and_master(self):
        ramp = np.repeat(np.array([0., .01, .18, .6, 1., 1.5], 'f')[:, None], 3, axis=1)
        for i in range(3):
            amounts = tuple(80 if j == i else 0 for j in range(3))
            settings = Adjustments(grade_hues=(240, 120, 0), grade_amounts=amounts, grade_overlap=0)
            out = apply_color(ramp, settings)
            self.assertEqual(np.argmax(out[i+1]), 2-i)
            np.testing.assert_array_equal(np.delete(out, i+1, 0), np.delete(ramp, i+1, 0))
            lighter = apply_color(ramp, replace(settings, grade_strength=40))
            self.assertLess(np.ptp(lighter[i+1]), np.ptp(out[i+1]))
        highlights = Adjustments(grade_amounts=(0, 0, 70))
        for key in ('grade_balance', 'grade_overlap'):
            moved = apply_color(ramp, replace(highlights, **{key: 100}))
            self.assertGreater(np.ptp(moved[2]), np.ptp(apply_color(ramp, highlights)[2]))

    def test_full_render_and_native_detail(self):
        pixels = np.random.default_rng(7).integers(100, 56000, (1120, 112, 3), dtype='uint16')
        for stock, strength in [('portra400', 0.), ('portra400', 1.), ('ir590aero', 1.)]:
            ir = IRCalibration.estimate(pixels, 'X-E1') if stock == 'ir590aero' else None
            frame = Frame(pixels, 1., 'test', 100, 42, 0., ir=ir)
            base = Adjustments(stock=stock, strength=strength, emulsion='auto')
            settings = replace(base, grade_amounts=(45, 15, 35), hsl=mixer(5, -28, 30, 15).hsl)
            full = frame.photo(settings, tiff=True)
            np.testing.assert_array_equal(full, frame.photo(replace(settings, emulsion='full'), tiff=True))
            view = dict(tiff=True, preview=True, detail=(.5, 1024/1120, 80, 64))
            crop = frame.photo(settings, **view)
            np.testing.assert_allclose(crop, full[992:1056, 16:96], atol=1, rtol=0)
            self.assertFalse(np.array_equal(crop, frame.photo(base, **view)))


if __name__ == '__main__':
    unittest.main()
