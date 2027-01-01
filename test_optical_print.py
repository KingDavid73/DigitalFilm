"""Negative-to-paper response, optical sampling and delivery checks."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from imaging import Frame, jpeg
from optical_print import PAPERS, SILVER, expose_paper, paper_padding, paper_settings
from portra import Adjustments, STOCKS, render, scan_slopes


class PaperTests(unittest.TestCase):
    def test_defaults_and_ranges(self):
        self.assertEqual(paper_settings({}), dict(paper='off', paper_amount=100, paper_ev=0.,
                         paper_yellow=0, paper_magenta=0, paper_contrast=0, paper_enlargement=6))
        for key, bad in [('paper', ['fiber']), ('paper', 'other'), ('paper_amount', -1),
                         ('paper_amount', 100.1), ('paper_ev', float('nan')), ('paper_ev', 2.5),
                         ('paper_magenta', -51), ('paper_contrast', 101), ('paper_yellow', '2'),
                         ('paper_enlargement', 0), ('paper_enlargement', 2.5), ('paper_ev', True)]:
            with self.subTest(key=key, value=bad), self.assertRaises(ValueError):
                paper_settings({key: bad})
        valid = paper_settings(dict(paper_ev=-.6, paper_magenta=30.))
        self.assertEqual(valid['paper_ev'], -.6)
        self.assertIs(type(valid['paper_magenta']), int)

    def test_developed_density_and_paper_response(self):
        stock = STOCKS['portra400']
        slopes = scan_slopes(stock, 0)
        # Read the centers of uniform steps, beyond the enlarger's optical spread.
        strip = np.linspace(-1., 1., 51, dtype='f').repeat(17)[None, :]
        layers = [gray + strip * slope for gray, slope in zip(stock.gray, slopes)]
        def expose(s):
            return expose_paper(layers, stock, slopes, s, 7.)[0, 8::17]
        for paper in sorted(set(PAPERS) - {'off'}):
            with self.subTest(paper=paper):
                s = Adjustments(paper=paper)
                a = expose(s)
                self.assertEqual(a.dtype, np.float32)
                self.assertTrue((np.diff(a, axis=0) >= 0).all())
                np.testing.assert_allclose(a[25], 10.**(-.735), atol=2e-6)
                self.assertTrue((a[25] > expose(replace(s, paper_ev=.5))[25]).all())
                self.assertTrue((a[25] < expose(replace(s, paper_ev=-.5))[25]).all())
                hard = expose(replace(s, paper_contrast=80))
                self.assertTrue((hard[15] < a[15]).all())
                self.assertTrue((hard[35] > a[35]).all())
                yellow = expose(replace(s, paper_yellow=20))
                magenta = expose(replace(s, paper_magenta=20))
                if paper in SILVER:
                    np.testing.assert_array_equal(a, yellow)
                    np.testing.assert_array_equal(a, magenta)
                else:
                    self.assertGreater(yellow[25, 2], a[25, 2])
                    self.assertGreater(magenta[25, 1], a[25, 1])
                    self.assertEqual(np.argmax(yellow[25] - a[25]), 2)
                    self.assertEqual(np.argmax(magenta[25] - a[25]), 1)

    def test_optical_scale_and_band_overlap(self):
        stock = STOCKS['portra400']
        slopes = scan_slopes(stock, 0)
        bars = np.zeros((101, 181), dtype='f')
        bars[:, ::4] = .12
        bars[::5] -= .18
        layers = [gray + bars for gray in stock.gray]
        for paper in sorted(set(PAPERS) - {'off'}):
            with self.subTest(paper=paper):
                contact = Adjustments(paper=paper, paper_enlargement=1)
                n = paper_padding(contact, 3.5)
                image = expose_paper(layers, stock, slopes, contact, 3.5)
                crop = expose_paper([a[40-n:60+n, 50-n:120+n] for a in layers],
                                    stock, slopes, contact, 3.5)
                np.testing.assert_array_equal(image[40:60, 50:120], crop[n:n+20, n:n+70])
                enlarged = expose_paper(layers, stock, slopes, replace(contact, paper_enlargement=6), 3.5)
                self.assertGreater(enlarged[40:60, 50:120].std(), image[40:60, 50:120].std())

    def test_all_stocks_and_exact_bypass(self):
        rgb = np.random.default_rng(73).uniform(.001, .9, (21, 25, 3)).astype('f')
        for key, stock in STOCKS.items():
            def draw(s):
                return render(rgb.copy(), s, 0., 7., (0, 0), 31, xe1_ir=stock.infrared)
            base = Adjustments(stock=key, scanner='frontier', film_scale='35mm')
            original = draw(base)
            for name in ('endura', 'fiber'):
                with self.subTest(stock=key, paper=name):
                    s = replace(base, paper=name)
                    full = draw(s)
                    self.assertTrue(np.isfinite(full).all())
                    self.assertGreaterEqual(full.min(), 0.)
                    self.assertLessEqual(full.max(), 1.)
                    if name in SILVER:
                        self.assertEqual(np.ptp(full, axis=2).max(), 0.)
                    np.testing.assert_array_equal(draw(replace(s, scanner='drum')), full)
                    np.testing.assert_array_equal(draw(replace(s, paper_amount=0)), original)
                    np.testing.assert_allclose(draw(replace(s, paper_amount=35)),
                                               original*.65 + full*.35, atol=3e-7)
                    np.testing.assert_array_equal(draw(replace(s, strength=0.)),
                                                  draw(replace(base, strength=0.)))

    def test_switched_dyes_silver_and_single_channel_filtration(self):
        lamp = np.full((13, 17, 3), (.7, .05, .05), dtype='f')

        def patch(stock, paper, **kwargs):
            settings = Adjustments(stock=stock, paper=paper, grain=0., **kwargs)
            return render(lamp.copy(), settings, 0., 7., (0, 0), 31)[6, 8]

        self.assertEqual(np.argmax(patch('switchazure', 'endura')), 2)
        for power in (1.3, 2., 2.5, 3.):
            for paper in SILVER:
                self.assertEqual(np.ptp(patch('portra400', paper, strength=power)), 0.)
        for paper in ('endura', 'crystal', 'pearl'):
            neutral = patch('trix400', paper)
            blue = patch('trix400', paper, paper_yellow=1)
            warm = patch('trix400', paper, paper_yellow=-1)
            self.assertLess(warm[2], neutral[2])
            self.assertGreater(blue[2], neutral[2])

    def test_detail_and_master_tiff(self):
        pixels = np.random.default_rng(43).integers(120, 63500, (321, 505, 3), dtype='uint16')
        frame = Frame(pixels, 1.6, 'Test', 200, 21, 0.)
        s = Adjustments(scanner='frontier', paper='pearl', paper_amount=65,
                        film_scale='35mm', master_negative=True, emulsion='auto')
        full = frame.photo(s, tiff=True)
        tile = frame.photo(s, preview=True, detail=(.5, .5, 103, 105), tiff=True)
        np.testing.assert_allclose(tile, full[108:213, 201:304], atol=1, rtol=0)
        np.testing.assert_array_equal(frame.photo(s, 320, tiff=True),
                                      frame.photo(replace(s, emulsion='full'), 320, tiff=True))

    def test_proof_export_and_six_times_difference(self):
        pixels = np.random.default_rng(31).integers(0, 256, (321, 505, 3), dtype='uint8')
        folder = Path(self.enterContext(TemporaryDirectory()))
        source = folder / 'frame.png'
        Image.fromarray(pixels).save(source)
        lib = Library([source], folder, drop_folder=folder / 'saved')
        data = dict(id=lib.current, format='jpeg', edge=320, stock='portra400',
                    scanner='frontier', paper='endura', master_negative=True)
        proof = lib.process(data, True, render_proof=True)[0]
        path = Path(lib.process(data, True)['path'])
        self.assertIn('Endura-Master', path.name)
        self.assertNotIn('Frontier', path.name)
        self.assertEqual(proof, path.read_bytes())
        result = lib.process(dict(data, format='tiff', paper_amount=75), True)
        with tifffile.TiffFile(result['path']) as tif:
            description = tif.pages[0].description
            self.assertIn('Endura Premier 75%', description)
            self.assertIn('Frontier scanner', description)
        s = Adjustments(scanner='frontier', paper='endura')
        a = lib.frame.photo(s, 320, preview=True)
        b = lib.frame.photo(replace(s, paper='off'), 320, preview=True)
        expected = np.minimum(255, np.abs(a.astype('i2') - b)*6).astype('u1')
        self.assertGreater(expected.mean(), 0.)
        stream = BytesIO()
        jpeg(expected, stream, 95)
        self.assertEqual(lib.process(dict(data, difference='paper'), False)[0], stream.getvalue())
