"""Opt-in OpenCL integration checks. See README for hardware and software test modes."""
from dataclasses import replace
import os
import unittest

import numpy as np

from gpu_manager import MAX_ERROR
from imaging import Frame
from portra import Adjustments, STOCKS, render


@unittest.skipUnless(os.environ.get('DIGITAL_FILM_TEST_OPENCL'), 'Requires an OpenCL test device')
class OpenCLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import pyopencl as cl
        from gpu_engine import Engine
        mode = os.environ['DIGITAL_FILM_TEST_OPENCL']
        if mode == 'software':
            device = next(d for p in cl.get_platforms() for d in p.get_devices()
                          if d.type & cl.device_type.CPU and 'cl_khr_fp64' in d.extensions.split())
            cls.engine = Engine(device)
        elif mode == 'gpu':
            cls.engine = Engine()
        else:
            raise ValueError('Set DIGITAL_FILM_TEST_OPENCL to software or gpu.')
        cls.band = np.random.default_rng(38).uniform(.0001, 1.25, (133, 263, 3)).astype('f')

    def compare(self, settings, edge=8256, band=None):
        source = self.band if band is None else band
        def run(engine):
            return render(source.copy(), settings, 0., 56000/edge, (15, 72), 19,
                          full_size=(edge, edge), accelerator=engine)
        a, b = run(None), run(self.engine)
        self.assertTrue(np.isfinite(b).all())
        np.testing.assert_allclose(a, b, rtol=0, atol=MAX_ERROR)

    def test_stocks_and_interlayer(self):
        for key in STOCKS:
            with self.subTest(stock=key):
                self.compare(Adjustments(stock=key, emulsion='full', grain=.9,
                                         interlayer=True, crossover=75), edge=6271)

    def test_grain_and_small_odd_edges(self):
        for edge in (2048, 8256):
            for grain in (0., 1.):
                for stock in ('portra400', 'velvia50', 'trix400'):
                    with self.subTest(stock=stock, grain=grain, edge=edge):
                        self.compare(Adjustments(stock=stock, grain=grain, emulsion='classic',
                                                 film_scale='35mm'), edge)
        self.compare(Adjustments(emulsion='full', film_scale='35mm'), band=self.band[:5, :3])
        self.compare(Adjustments(development='push', spectral=True, strength=1.8,
                                 emulsion='auto', film_scale='35mm'))

    def test_print_from_developed_density(self):
        for stock, paper, amount in (('portra400', 'endura', 45), ('velvia50', 'crystal', 100),
                                     ('trix400', 'fiber', 100)):
            with self.subTest(stock=stock, paper=paper):
                self.compare(Adjustments(stock=stock, paper=paper, paper_amount=amount,
                                         paper_enlargement=1, emulsion='full', scanner='frontier',
                                         grain=.8, film_scale='35mm', interlayer=True))

    def test_chemical_and_spectral_response(self):
        for stock, light in (('portra400', 'daylight'), ('velvia50', 'shade'), ('cinestill800t', 'led')):
            with self.subTest(stock=stock, light=light):
                self.compare(Adjustments(stock=stock, spectral_light=light, chemistry=137,
                                         emulsion='full', interlayer=True, grain=.8, film_scale='35mm',
                                         paper='endura' if stock == 'velvia50' else 'off'))

    def test_emulsion_structure(self):
        for key in ('portra400', 'velvia50', 'hp5plus'):
            for mode, clump, tone, detail in [('classic', 80, -45, 10), ('full', 50, -25, -20),
                                               ('auto', 0, 100, 60), ('full', 95, 0, -60)]:
                with self.subTest(stock=key, emulsion=mode, clump=clump):
                    self.compare(Adjustments(stock=key, film_scale='35mm', emulsion=mode,
                                             grain_size=130, grain_tone=tone, grain_clump=clump,
                                             dye_spread=35, film_detail=detail, interlayer=True))
        self.compare(Adjustments(grain_size=50, grain_tone=50, grain_clump=50,
                                 emulsion='classic', dye_spread=80, film_detail=100), 2048)
        self.compare(Adjustments(grain=0., dye_spread=100, film_detail=80, paper='fiber'))

    def test_film_density(self):
        for stock, paper in [('portra400', 'endura'), ('velvia50', 'crystal'),
                             ('trix400', 'fiber'), ('ir590aero', 'off')]:
            for amount, mode in [(60, 'full'), (-100, 'classic')]:
                with self.subTest(stock=stock, amount=amount):
                    self.compare(Adjustments(stock=stock, film_toe=20, film_midtones=45, film_shoulder=40,
                                             density_color=-amount, density_detail=amount,
                                             film_scale='35mm', emulsion=mode, grain_clump=50,
                                             dye_spread=35, film_detail=-20, interlayer=True,
                                             paper=paper, paper_amount=50, scanner='noritsu'))

    def test_film_lab_and_scatter(self):
        for key in ('portra400', 'trix400', 'velvia50', 'ir590aero'):
            with self.subTest(stock=key):
                self.compare(Adjustments(stock=key, lab_ei=-.7, lab_process=1,
                                         lab_lock=(.2, -.1, .35), lab_mode='locked', lab_red=5,
                                         emulsion='full', film_scale='35mm', scatter_amount=70,
                                         grain_clump=30, calibration_stock=100, interlayer=True,
                                         scanner='noritsu', paper_amount=55,
                                         paper='fiber' if key=='trix400' else 'endura'))

    def test_native_detail_and_parallel_bands(self):
        pixels = np.random.default_rng(12).integers(0, 65535, (1150, 2170, 3), dtype=np.uint16)
        frame = Frame(pixels, 1.3, 'Test', 100, 72, 0.)
        s = Adjustments(film_scale='35mm', grain=.6, emulsion='auto', scan_enabled=True,
                        interlayer=True, highlight_color=35)
        a = frame.photo(s, tiff=True, accelerator=self.engine)
        b = frame.photo(replace(s, emulsion='full'), tiff=True, accelerator=self.engine)
        np.testing.assert_array_equal(a, b)
        np.testing.assert_allclose(frame.photo(s, tiff=True), a, rtol=0, atol=1)
        detail = frame.photo(s, tiff=True, preview=True, detail=(.5, 735/1150, 380, 230))
        np.testing.assert_allclose(a[620:850, 895:1275], detail, rtol=0, atol=1)
        master = replace(s, scanner='frontier', master_negative=True)
        accelerated = frame.photo(master, edge=720, tiff=True, accelerator=self.engine)
        np.testing.assert_allclose(accelerated, frame.photo(master, edge=720, tiff=True), rtol=0, atol=1)
