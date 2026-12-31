"""Optics at the exposure stage and across banded, grain-bearing renders."""
from dataclasses import replace
import unittest
from unittest.mock import patch

import numpy as np

from imaging import Frame
from infrared import sensor_records
from optics import apply_optics, extra_padding
from portra import Adjustments, render
from stocks import STOCKS


def source(channels=3):
    records = np.full((97, 129, channels), .08, dtype='f')
    records[40:57, 60:69] = 2.
    return records


def exposed(settings, boost=0., pitch=7.):
    stock = STOCKS[settings.stock]
    records = source(stock.sensitivity.shape[0])
    apply_optics(records, settings.film_pitch(pitch), stock, boost, settings)
    return records


class OpticsTests(unittest.TestCase):
    def test_stock_and_custom_at_higher_strength(self):
        stock = Adjustments(stock='cinestill800t')
        off = replace(stock, halation='off')
        custom = replace(stock, halation='custom')
        baseline = exposed(off)
        np.testing.assert_array_equal(baseline, source())
        reflection = exposed(stock) - baseline
        self.assertGreater(reflection.max(), .01)
        for boost, multiplier in ((1., 3.), (1.5, 4.)):
            np.testing.assert_allclose(exposed(stock, boost) - baseline,
                                       reflection * multiplier, atol=1e-7)
            np.testing.assert_array_equal(exposed(custom, boost), exposed(custom))
        np.testing.assert_array_equal(exposed(replace(custom, halo_amount=0)), baseline)
        np.testing.assert_array_equal(exposed(replace(custom, stock='portra400')), exposed(custom))

    def test_tint_threshold_and_source_detail(self):
        custom = Adjustments(halation='custom', halo_tint=100)
        result = exposed(custom)
        self.assertGreater(result[48, 59, 0], .12)
        np.testing.assert_array_equal(result[..., 1:], source()[..., 1:])
        np.testing.assert_array_equal(result[40:57, 60:69], source()[40:57, 60:69])
        np.testing.assert_array_equal(exposed(replace(custom, halo_threshold=4.)), source())
        neutral = exposed(replace(custom, halo_tint=0))
        np.testing.assert_array_equal(neutral[..., 0], neutral[..., 2])
        for key in ('trix400', 'hp5plus', 'delta3200', 'hie', 'ir590mono'):
            s = replace(custom, stock=key)
            np.testing.assert_array_equal(exposed(s), exposed(replace(s, halo_tint=0)))
            self.assertGreater(exposed(s)[48, 59, 0], .12)

    def test_bloom_and_diffusion_are_independent(self):
        s = Adjustments(halation='custom', bloom=70, diffusion=65)
        halo = exposed(replace(s, bloom=0, diffusion=0)) - source()
        bloom = exposed(Adjustments(bloom=70)) - source()
        diffuse = exposed(Adjustments(diffusion=65)) - source()
        np.testing.assert_allclose(exposed(s), source() + halo + bloom + diffuse, atol=3e-7)
        self.assertGreater(bloom[48, 42, 0], halo[48, 42, 0])
        np.testing.assert_array_equal(bloom[..., 0], bloom[..., 2])
        # Lower-contrast subject detail only softens with diffusion.
        midtones = np.where(source() > 1., np.float32(.25), source())
        before = midtones.copy()
        apply_optics(midtones, 7., STOCKS[s.stock], 0., replace(s, diffusion=0))
        np.testing.assert_array_equal(midtones, before)
        apply_optics(midtones, 7., STOCKS[s.stock], 0., s)
        self.assertLess(midtones.std(), before.std())
        self.assertAlmostEqual(midtones.mean(), before.mean(), places=6)

    def test_flat_color_and_grain_survive(self):
        s = Adjustments(scan_enabled=True, emulsion='full')
        rgb = np.empty((64, 256, 3), dtype='uint16')
        rgb[:] = [59200, 48100, 42000]
        frame = Frame(rgb, 1., 'test', 100, 15, 0.)
        baseline = frame.photo(s, tiff=True)
        self.assertGreater(baseline[..., 1].std(), 1.)
        custom = replace(s, halation='custom', halo_threshold=0., bloom=100, diffusion=100)
        np.testing.assert_array_equal(frame.photo(custom, tiff=True), baseline)

    def test_scale_and_support(self):
        s = Adjustments(halation='custom', halo_radius=80)
        self.assertGreater(exposed(replace(s, film_scale='35mm'))[48, 40, 0],
                           exposed(s)[48, 40, 0])
        self.assertGreater(exposed(s)[48, 40, 0], exposed(replace(s, halo_radius=26))[48, 40, 0])
        stock = STOCKS[s.stock]
        self.assertEqual(extra_padding(Adjustments(), stock, 7.), 0)
        self.assertEqual(extra_padding(replace(s, strength=0.), stock, 7.), 0)
        self.assertGreater(extra_padding(s, stock, 4.), extra_padding(s, stock, 7.))

    def test_ir_reconstruction_precedes_glow_and_clean_bypasses(self):
        s = Adjustments(stock='ir590aero', ir_filter='river', grain=0., auto=False)
        active = replace(s, halation='custom', bloom=60, diffusion=50)
        rgb = source()
        rgb[:45, :, 2] *= .6

        def scan(settings, before=False):
            return render(rgb.copy(), settings, 0., 7., (0, 0), 12, before=before, xe1_ir=True)

        with patch('portra.sensor_records', wraps=sensor_records) as reconstruct:
            changed = scan(active)
            np.testing.assert_array_equal(reconstruct.call_args.args[0], rgb)
        self.assertGreater(np.max(np.abs(changed - scan(s))), .01)
        np.testing.assert_array_equal(scan(active, before=True), rgb)
        np.testing.assert_array_equal(scan(replace(active, strength=0.)), rgb)

    def test_bright_source_at_band_seam(self):
        # A narrow, tall frame places a real band seam at row 1024. Keep the
        # detail viewport over that seam while moving its own boundary away.
        pixels = np.full((4096, 80, 3), 1800, dtype='uint16')
        pixels[1018:1029, 33:48] = 64000
        frame = Frame(pixels, 2., 'test', 100, 15, 0.)
        for scale in ('645', '35mm'):
            for strength in (1., 2., 3.):
                s = Adjustments(halation='custom', halo_radius=150, halo_amount=200,
                                bloom=60, diffusion=50, emulsion='auto',
                                film_scale=scale, strength=strength)
                full = frame.photo(s, tiff=True)
                detail = frame.photo(replace(s, emulsion='full'), tiff=True, preview=True,
                                     detail=(.5, .25, 64, 128))
                np.testing.assert_allclose(detail, full[960:1088, 8:72], atol=1, rtol=0)


if __name__ == '__main__':
    unittest.main()
