"""Regression checks for global contrast and source-detail adjustments."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from corrections import contrast, detail_radii, detail_signal
from imaging import Frame
from infrared import IRCalibration
from portra import Adjustments


class ContrastTests(unittest.TestCase):
    def test_pivot_endpoints_and_monotonicity(self):
        ramp = np.repeat(np.linspace(0., 1., 10001, dtype='f')[:, None], 3, axis=1)
        self.assertIs(contrast(ramp, 0), ramp)
        for amount in (-100, -25, 25, 100):
            result = contrast(ramp, amount)
            self.assertEqual(result.dtype, np.float32)
            np.testing.assert_array_equal(result[[0, 1800, -1]], ramp[[0, 1800, -1]])
            self.assertTrue(np.all(np.diff(result[:, 0]) > 0.))
            self.assertLess((result[400, 0] - .04) * amount, 0.)
            self.assertGreater((result[6000, 0] - .6) * amount, 0.)

    def test_hue_and_output_range(self):
        rgb = np.random.default_rng(46).random((50, 80, 3), dtype='f')
        for amount in (-100, 0, 100):
            for detail in (-.065, .065):
                out = contrast(rgb, amount, detail)
                self.assertTrue(np.all((0. <= out) & (out <= 1.)))
                # All three channels use one gain, including saturated colors.
                np.testing.assert_allclose(out[..., :1]*rgb, rgb[..., :1]*out, atol=2e-7)
        hdr = np.array([[1.2, .5, -.08], [1.7, 1.7, 1.7]], dtype='f')
        np.testing.assert_array_equal(contrast(hdr, 100), hdr)

    def test_texture_and_clarity_target_distinct_scales(self):
        # In the GFX-sized image the fine filter favors ~10 px features,
        # and the broad filter favors ~50 px features.
        def response(period, texture, clarity):
            y = .18 + .02 * np.sin(np.arange(8256, dtype='f') * (2*np.pi / period))
            rgb = np.repeat(y[None, :, None], 3, axis=2)
            local = detail_signal(rgb, detail_radii(8256), 1., texture, clarity)
            return contrast(rgb, 0, local).std() / rgb.std()

        for period, other, controls in [(10, 50, (100, 0)), (50, 10, (0, 100))]:
            t, c = controls
            self.assertGreater(response(period, t, c), 1.35)
            self.assertLess(response(period, -t, -c), .65)
            self.assertLess(response(other, t, c), 1.15)

    def test_flat_source_keeps_generated_grain(self):
        f = Frame(np.full((56, 100, 3), 14000, dtype='uint16'), 1., 'test', 100, 18, 0.)
        settings = Adjustments(scan_enabled=True, emulsion='auto')
        baseline = f.photo(settings, tiff=True)
        self.assertGreater(baseline.std(), 1.)
        for value in (-100, 100):
            actual = f.photo(replace(settings, texture=value, clarity=value,
                                     microcontrast=value), tiff=True)
            np.testing.assert_array_equal(actual, baseline)

    def test_microcontrast_prefers_subtle_real_variation(self):
        phase = np.sin(np.arange(1024, dtype='f') * (2*np.pi / 20))

        def response(amplitude, amount, noise=.003):
            values = .18 + phase * amplitude
            rgb = np.repeat(values[None, :, None], 3, axis=2)
            field = detail_signal(rgb, detail_radii(8256), 1., 0, 0, amount, noise)
            return contrast(rgb, 0, field).std() / rgb.std()

        self.assertGreater(response(.01, 100), 1.35)
        self.assertLess(response(.01, -100), .65)
        self.assertAlmostEqual(response(.16, 100), 1., delta=.02)
        self.assertAlmostEqual(response(.01, 100, .032), 1., delta=.02)
        self.assertAlmostEqual(response(.0001, 100), 1., delta=.001)

        # Reducing every slider together must not invert low-contrast texture.
        x = np.repeat((.12 + phase * .01)[None, :, None], 3, axis=2)
        field = detail_signal(x, detail_radii(8256), 1., -100, -100, -100, .003)
        result = contrast(x, -100, field)
        self.assertGreater(np.corrcoef(x.ravel(), result.ravel())[0, 1], .9)

    def test_band_boundary_and_100_percent(self):
        # Narrow image with a long vertical side crosses the 1024-row seam.
        rgb = np.random.default_rng(20).integers(100, 48000, (1331, 175, 3), dtype='uint16')
        for stock in ('portra400', 'ir590aero'):
            ir = IRCalibration.estimate(rgb, 'X-E1') if stock == 'ir590aero' else None
            f = Frame(rgb, 1., 'test', 100, 15, 0., ir=ir, is_raw=True)
            s = Adjustments(stock=stock, contrast=39, texture=54, clarity=-32,
                            microcontrast=68, gradation=48, emulsion='auto')
            full = f.photo(s, tiff=True)
            np.testing.assert_array_equal(full, f.photo(replace(s, emulsion='full'), tiff=True))
            crop = f.photo(s, tiff=True, preview=True, detail=(80/175, 1024/1331, 100, 96))
            np.testing.assert_allclose(crop, full[976:1072, 30:130], atol=1, rtol=0)

    def test_workflow_and_validation(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'tones.png'
            Image.linear_gradient('L').convert('RGB').save(path)
            lib = Library([path], Path(tmp) / 'scratch')
            data = dict(id=lib.current, base='clean', format='tiff')
            opt = dict(contrast=55, texture=-15, clarity=22, microcontrast=25, gradation=-38)
            for key in opt:
                for invalid in (True, .3, -101, 101, float('nan')):
                    with self.assertRaises(ValueError):
                        lib.process({**data, key: invalid}, False)
            before = lib.process(dict(data, before=True, **opt), False)[0]
            self.assertEqual(before, lib.process(data, False)[0])
            self.assertNotEqual(before, lib.process(dict(data, **opt), False)[0])
            dest = lib.process(dict(data, **opt), True)['path']
            with tifffile.TiffFile(dest) as tif:
                for key, value in opt.items():
                    self.assertIn(f'{key} {value:+d}', tif.pages[0].description)
                expected = Frame.open(path).photo(Adjustments(strength=0, **opt), tiff=True)
                np.testing.assert_array_equal(tif.asarray(), expected)


if __name__ == '__main__':
    unittest.main()
