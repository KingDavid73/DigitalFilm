"""Scanner characteristics and boundaries independent of camera decoding."""
import unittest

import numpy as np

from portra import Adjustments, STOCKS, render
from virtual_scanner import SCANNERS, apply_scanner, scanner_padding, scanner_settings


def settings(key, amount=100):
    return Adjustments(scanner=key, scanner_amount=amount)


class ScannerTests(unittest.TestCase):
    def test_defaults_and_validation(self):
        self.assertEqual(scanner_settings({}), dict(scanner='original', scanner_amount=100))
        for key in SCANNERS:
            for value in (0, 30., 100):
                data = scanner_settings(dict(scanner=key, scanner_amount=value))
                self.assertEqual(data, dict(scanner=key, scanner_amount=value))
                self.assertIs(type(data['scanner_amount']), int)
        for name in ('Flatbed', None, ['drum'], 5, True):
            with self.assertRaises(ValueError):
                scanner_settings(dict(scanner=name))
        for value in (-1, 101, 12.5, '4', None, True, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                scanner_settings(dict(scanner_amount=value))

    def test_exact_bypass_and_interpolation(self):
        rgb = np.random.default_rng(28).uniform(-.1, 1.1, size=(49, 68, 3)).astype('f')
        rgb.setflags(write=False)
        for name in SCANNERS:
            with self.subTest(name=name):
                off = settings(name, 0)
                self.assertIs(apply_scanner(rgb, off, 4.), rgb)
                self.assertEqual(scanner_padding(off, 4.), 0)
                full = apply_scanner(rgb, settings(name), 4.)
                self.assertEqual(full.dtype, np.float32)
                self.assertTrue(np.isfinite(full).all())
                if name == 'original':
                    self.assertIs(full, rgb)
                else:
                    self.assertGreater(np.max(np.abs(full - rgb)), .01)
                    partial = apply_scanner(rgb, settings(name, 35), 4.)
                    np.testing.assert_allclose(partial, rgb * .65 + full * .35, atol=2e-7)

    def test_profiles_follow_stock_scan_including_ir_and_mono(self):
        rgb = np.random.default_rng(9).uniform(.001, .95, (27, 35, 3)).astype('f')
        for stock, data in STOCKS.items():
            mono = data.sensitivity.shape[0] == 1
            def scan(key):
                opt = Adjustments(stock=stock, grain=0., scanner=key, film_scale='35mm')
                return render(rgb.copy(), opt, 0., 7., (0, 0), 1, xe1_ir=data.infrared)
            original = scan('original')
            for key in SCANNERS:
                with self.subTest(stock=stock, scanner=key):
                    expected = apply_scanner(original, settings(key), 4.5, mono=mono)
                    result = scan(key)
                    np.testing.assert_array_equal(result, expected)
                    self.assertTrue(np.isfinite(result).all())
                    if mono:
                        self.assertEqual(np.ptp(result, axis=-1).max(), 0.)

    def test_neutral_ramps_and_extended_range(self):
        ramp = np.linspace(-.2, 1.5, 3001, dtype='f').reshape(1, -1, 1).repeat(3, axis=2)
        for key in SCANNERS:
            with self.subTest(key=key):
                norm = apply_scanner(ramp, settings(key), 4.)
                mono = apply_scanner(ramp, settings(key), 4., mono=True)
                np.testing.assert_array_equal(norm, mono)
                np.testing.assert_array_equal(norm[..., 0], norm[..., 1])
                np.testing.assert_array_equal(norm[..., 0], norm[..., 2])
                self.assertTrue((np.diff(norm[0, :, 0]) > 0).all())
                self.assertLess(norm.min(), 0.)
                self.assertGreater(norm.max(), 1.)

    def test_lab_response_and_channel_separation(self):
        def patch(key, rgb):
            swatch = np.full((1, 1, 3), rgb, dtype='f')
            return apply_scanner(swatch, settings(key), 6.)[0, 0]

        self.assertLess(patch('frontier', .02)[0], .02)
        self.assertGreater(patch('noritsu', .02)[0], .02)
        self.assertGreater(patch('minilab', .4)[0], .48)
        self.assertLess(patch('neutral', 1.)[0], .9)
        self.assertAlmostEqual(patch('drum', .18)[0], .18, places=6)
        magenta = (.42, .09, .38)
        self.assertGreater(np.ptp(patch('frontier', magenta)), np.ptp(patch('noritsu', magenta)))
        self.assertGreater(np.ptp(patch('minilab', magenta)), np.ptp(patch('neutral', magenta)))

    def test_aperture_scale_and_sharpening(self):
        bars = np.full((31, 128, 3), .25, dtype='f')
        bars[:, ::2] += .015
        def modulation(name, pitch):
            return np.ptp(apply_scanner(bars, settings(name), pitch)[15, 32:-32, 0])

        self.assertGreater(modulation('drum', 4.), modulation('frontier', 4.))
        self.assertGreater(modulation('frontier', 4.), modulation('minilab', 4.))
        self.assertLess(modulation('noritsu', 4.), modulation('noritsu', 7.))
        self.assertGreater(modulation('drum', 4.), .015)

    def test_support_is_sufficient_for_detail_and_tiny_inputs(self):
        rng = np.random.default_rng(5)
        rgb = rng.normal(.18, .24, (131, 173, 3)).astype('f')
        for name in SCANNERS:
            opt = settings(name)
            for pitch in (2.9, 6.8, 31.):
                with self.subTest(name=name, pitch=pitch):
                    n = scanner_padding(opt, pitch)
                    whole = apply_scanner(rgb, opt, pitch)
                    tile = apply_scanner(rgb[40-n:80+n, 51-n:112+n], opt, pitch)
                    np.testing.assert_array_equal(whole[40:80, 51:112], tile[n:n+40, n:n+61])
                    self.assertTrue(np.isfinite(apply_scanner(rgb[:1, :2], opt, pitch)).all())
