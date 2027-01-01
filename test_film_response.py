"""Development, spectral integration and edit delivery regressions."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from development import spectral_records
from film_response import LIGHTS, response_settings, spectral_exposure
from imaging import Frame, jpeg
from portra import Adjustments, STOCKS, develop, render
from spectral_data import ILLUMINANTS, SENSITIVITY
from stocks import COLOR_RESPONSE


class FilmColorTests(unittest.TestCase):
    def test_defaults_and_validation(self):
        defaults = dict(chemistry=0, spectral_light='original', spectral_amount=100)
        self.assertEqual(response_settings({}), defaults)
        self.assertEqual(response_settings(dict(response_on=False, chemistry=200, spectral_light='shade')),
                         defaults)
        for key, bad in [('chemistry', 201), ('spectral_amount', -1), ('chemistry', 12.5),
                         ('spectral_light', ['led']), ('spectral_light', 'unknown'),
                         ('response_on', 0), ('chemistry', True), ('spectral_amount', float('nan'))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                response_settings({key: bad})

    def test_uniform_interaction_and_exposure_dependency(self):
        # Hold the first film record constant. Vary only the second in a flat
        # exposure, where the spatial Interlayer effect has nothing to act on.
        for key in sorted(COLOR_RESPONSE):
            stock = STOCKS[key]

            def red(amount, green, level=.18):
                rgb = np.full((12, 17, 3), (1., green, 1.), dtype='f') * level
                s = Adjustments(stock=key, chemistry=amount)
                return develop(rgb, 7., stock, interlayer=True, settings=s)[0][5, 10]

            with self.subTest(stock=key):
                self.assertEqual(red(0, 2.), red(0, .5))
                delta = red(100, .5) - red(100, 2.)
                self.assertGreater(-delta if stock.reversal else delta, .005)
                self.assertGreater(abs(red(200, .5) - red(200, 2.)), abs(delta))
                self.assertLess(abs(red(100, .5, .0001) - red(100, 2., .0001)), abs(delta))

    def test_light_profiles_scale_and_keep_the_stock_neutral_response(self):
        self.assertEqual(set(LIGHTS) - {'original'}, set(ILLUMINANTS))
        self.assertEqual(set(SENSITIVITY), set(COLOR_RESPONSE))
        self.assertEqual(np.asarray(list(SENSITIVITY.values())).shape, (7, 3, 31))
        ramp = np.geomspace(.0001, 8., 63).astype('f')[None, :, None].repeat(3, axis=-1)
        samples = np.array([[[0, 0, 0], [.6, .15, .1], [.035, .3, .17], [.1, .15, .48],
                             [-.2, 1., 3.], [0., 0., 1.]]], dtype='f')
        for key in sorted(COLOR_RESPONSE):
            stock = STOCKS[key]
            # Test a neutral wedge without light bleeding from the bright end.
            # On 800T a real red halo is chromatic and should interact.
            base = Adjustments(stock=key, halation='off')
            baseline = develop(ramp @ stock.sensitivity.T, 7., stock, settings=base)
            exposures = []
            for light in ILLUMINANTS:
                with self.subTest(stock=key, light=light):
                    s = replace(base, spectral_light=light, chemistry=200)
                    records = spectral_exposure(ramp, stock, s)
                    np.testing.assert_allclose(develop(records, 7., stock, settings=s), baseline, atol=2e-6)
                    out = spectral_exposure(samples, stock, s)
                    exposures.append(out)
                    self.assertTrue(np.isfinite(out).all())
                    self.assertGreaterEqual(out.min(), 0.)
                    np.testing.assert_array_equal(out[0, 0], np.zeros(3))
                    np.testing.assert_allclose(spectral_exposure(4*samples, stock, s), 4*out, atol=1e-6)
            for i, a in enumerate(exposures):
                for b in exposures[:i]:
                    self.assertGreater(np.max(abs(a-b)), .001)

    def test_colored_halo_participates_in_development(self):
        stock = STOCKS['cinestill800t']
        ramp = np.geomspace(.0001, 8., 63).astype('f')[None, :, None].repeat(3, axis=-1)
        active = Adjustments(stock='cinestill800t', chemistry=100, spectral_light='daylight')
        def negative(s):
            return np.array(develop(spectral_exposure(ramp, stock, s), 7., stock, settings=s))
        delta = negative(active) - negative(replace(active, chemistry=0))
        self.assertGreater(abs(delta).max(), .001)
        self.assertTrue(np.isfinite(delta).all())

    def test_legacy_mix_and_disabled_paths(self):
        rgb = np.random.default_rng(7).uniform(.001, .8, (23, 37, 3)).astype('f')
        p = STOCKS['portra400']
        s = Adjustments(spectral=True, spectral_light='daylight')
        daylight = spectral_exposure(rgb, p, s)
        legacy = spectral_records(rgb)
        self.assertGreater(np.max(abs(daylight - legacy)), .002)
        np.testing.assert_array_equal(daylight, spectral_exposure(rgb, p, replace(s, spectral=False)))
        np.testing.assert_allclose(spectral_exposure(rgb, p, replace(s, spectral_amount=45)),
                                   .45*daylight+.55*legacy, atol=2e-7)
        for key, stock in STOCKS.items():
            def draw(opt):
                return render(rgb.copy(), opt, 0., 7., (0, 0), 24, xe1_ir=stock.infrared)
            with self.subTest(stock=key):
                self.assertIs(stock.metadata(key)['color_response'], key in COLOR_RESPONSE)
                original = Adjustments(stock=key, spectral=True)
                off = replace(original, spectral_light='led', spectral_amount=0)
                both = replace(original, spectral_light='led', chemistry=100)
                np.testing.assert_array_equal(draw(original), draw(off))
                np.testing.assert_array_equal(draw(replace(original, strength=0)), draw(replace(both, strength=0)))
                if key not in COLOR_RESPONSE:
                    np.testing.assert_array_equal(draw(original), draw(both))
                else:
                    self.assertGreater(np.mean(abs(draw(original)-draw(both))), .002)

    def test_master_detail_and_combined_settings(self):
        pixels = np.random.default_rng(7).integers(121, 64300, (321, 505, 3), dtype='uint16')
        frame = Frame(pixels, 1.6, 'Test', 200, 21, 0.)
        s = Adjustments(chemistry=120, spectral_light='tungsten', development='push', spectral=True,
                        spectral_amount=80, interlayer=True, paper='crystal', paper_amount=48,
                        scanner='noritsu', film_scale='35mm', master_negative=True, emulsion='auto')
        full = frame.photo(s, tiff=True)
        tile = frame.photo(s, preview=True, detail=(.5, .5, 103, 105), tiff=True)
        np.testing.assert_allclose(tile, full[108:213, 201:304], atol=1, rtol=0)
        np.testing.assert_array_equal(frame.photo(s, 320, tiff=True),
                                      frame.photo(replace(s, emulsion='full'), 320, tiff=True))
        original = replace(s, chemistry=0, spectral_light='original')
        self.assertFalse(np.array_equal(full, frame.photo(original, tiff=True)))

    def test_proof_metadata_and_all_six_times_views(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        source = folder / 'frame.png'
        pixels = np.random.default_rng(33).integers(0, 255, (321, 505, 3), dtype='uint8')
        Image.fromarray(pixels).save(source)
        lib = Library([source], folder, drop_folder=folder / 'saved')
        data = dict(id=lib.current, format='jpeg', edge=320, stock='portra400', spectral=True,
                    chemistry=110, spectral_light='led', master_negative=True)
        proof = lib.process(data, True, render_proof=True)[0]
        path = Path(lib.process(data, True)['path'])
        self.assertIn('Chem110-Led100', path.name)
        self.assertNotIn('D65', path.name)
        self.assertEqual(proof, path.read_bytes())
        result = lib.process(dict(data, format='tiff', spectral_amount=70), True)
        with tifffile.TiffFile(result['path']) as tif:
            desc = tif.pages[0].description
            self.assertIn('daylight spectral model', desc)
            self.assertIn('spectral light LED-B3 70%', desc)
            self.assertIn('color interaction 110%', desc)
        s = Adjustments(spectral=True, chemistry=110, spectral_light='led')
        a = lib.frame.photo(s, 320, preview=True)
        for group, control in [('response', Adjustments(spectral=True)),
                               ('chemistry', replace(s, chemistry=0)),
                               ('spectrum', replace(s, spectral_light='original'))]:
            b = lib.frame.photo(control, 320, preview=True)
            expected = np.minimum(255, np.abs(a.astype('i2') - b)*6).astype('u1')
            self.assertGreater(expected.mean(), 0.)
            stream = BytesIO()
            jpeg(expected, stream, 95)
            self.assertEqual(lib.process(dict(data, difference=group), False)[0], stream.getvalue())
