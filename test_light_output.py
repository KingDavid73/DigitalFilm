"""Exercise the new layers through the same Library calls as the editor."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image
import tifffile

from app import Library
from imaging import Frame, display_rgb
from dataclasses import replace
from portra import Adjustments, render
from corrections import LUMA
from local_light import LocalLight


class LightingOutputTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        path = self.root / 'photo.png'
        a = np.random.default_rng(90).integers(24, 210, (365, 480, 3), dtype='uint8')
        Image.fromarray(a).save(path)
        self.lib = Library([path], self.root / 'scratch', preference=self.root / 'prefs.json')
        self.edit = dict(id=self.lib.current, format='jpeg', angle=.7,
                         repairs=[dict(x=.32, y=.52, r=.07, kind='clone', sx=.55, sy=.57)],
                         studio=dict(style='softbox', amount=73, angle=22, key_temperature=3200,
                                     rim_temperature=9400, rim_gel_strength=78),
                         masks=[dict(type='linear', ev=-.25)],
                         brush=[dict(ev=.45, range='midtones', strokes=[
                             dict(points=[[.1, .3], [.3, .5], [.7, .6]], r=.13, flow=47)])])

    def test_direction_fill_spill_and_headroom(self):
        def gain(**kwargs):
            light = LocalLight.from_data(dict(studio=dict(amount=100, style='split', rim=0, **kwargs)))
            rgb = np.full((350, 520, 3), .18, dtype='f')
            return light.apply(rgb, 0, 0, 520, 350)
        left = gain(side='left', fill=0)
        self.assertGreater(left[157, 205], left[157, 315])
        self.assertLess(left[0, 0], 1.)
        np.testing.assert_allclose(gain(side='right', fill=0)[:, ::-1], left, atol=1e-6)
        self.assertGreater(gain(fill=95)[157, 315], left[157, 315])
        self.assertIsNone(LocalLight.from_data(dict(studio=dict(amount=0))))
        for invalid in [None, dict(rx=0), dict(side='north'), dict(amount=175), dict(command='open')]:
            with self.assertRaises(ValueError):
                LocalLight.from_data(dict(studio=invalid))

    def test_independent_key_and_rim_rotation(self):
        def gain(**patch):
            studio=dict(style='split', amount=100, fill=0, rim=0,
                        x=.5,y=.5,rx=.43,ry=.43) | patch
            return LocalLight.from_data(dict(studio=studio)).apply(
                np.full((301,301,3),.18,'f'),0,0,301,301)
        old = gain()
        np.testing.assert_array_equal(old, gain(key_angle=0, rim_angle=0))
        # On a circular subject, rotating the key rotates its light field.
        np.testing.assert_allclose(gain(key_angle=90), np.rot90(old,-1), atol=2e-6)
        np.testing.assert_allclose(gain(key_angle=-90), np.rot90(old,1), atol=2e-6)
        np.testing.assert_allclose(gain(key_angle=180), np.rot90(old,2), atol=2e-6)
        np.testing.assert_array_equal(gain(rim_angle=120), old)
        # Key strength, background and the subject area remain unchanged
        # when only the rim rotates. The rim lift moves to another edge.
        right = gain(rim=100)
        left = gain(rim=100,rim_angle=180)
        self.assertGreater(right[150,250]-old[150,250], left[150,250]-old[150,250])
        self.assertGreater(left[150,50]-old[150,50], right[150,50]-old[150,50])
        self.assertEqual(right[0,0],left[0,0])
        for field in ('key_angle','rim_angle'):
            for val in (181,-181,'90',True,float('nan')):
                with self.subTest(field=field,val=val), self.assertRaises(ValueError):
                    gain(**{field:val})

    def test_independent_key_and_rim_softness(self):
        def gain(**patch):
            studio=dict(style='split', amount=100, fill=0, rim=0,
                        x=.5,y=.5,rx=.43,ry=.43) | patch
            return LocalLight.from_data(dict(studio=studio)).apply(
                np.full((301,301,3),.18,'f'),0,0,301,301)
        preset=gain()
        np.testing.assert_array_equal(preset,gain(key_softness=50,rim_softness=50))
        hard=gain(key_softness=0)
        soft=gain(key_softness=100)
        slope=lambda a: np.max(np.abs(np.diff(a[150,80:221])))
        self.assertGreater(slope(hard),3*slope(preset))
        self.assertGreater(slope(preset),3*slope(soft))
        self.assertEqual(hard[150,150],soft[150,150])
        self.assertEqual(hard[0,0],soft[0,0])
        np.testing.assert_array_equal(preset,gain(rim_softness=100))
        hard_rim=gain(rim=100,rim_softness=0)-preset
        normal_rim=gain(rim=100)-preset
        soft_rim=gain(rim=100,rim_softness=100)-preset
        self.assertGreater(soft_rim[150,200],normal_rim[150,200]+.1)
        self.assertGreater(normal_rim[150,200],hard_rim[150,200])
        self.assertGreater(hard_rim[150,257],hard_rim[150,200]+.3)
        self.assertEqual(hard_rim[0,0],soft_rim[0,0])
        for field in ('key_softness','rim_softness'):
            for val in (-1,101,'50',True,float('nan')):
                with self.subTest(field=field,val=val), self.assertRaises(ValueError):
                    gain(**{field:val})

    @staticmethod
    def _lit(patch, **settings):
        data = dict(style='split', amount=100, fill=0, rim=100,
                    x=.5, y=.5, rx=.43, ry=.43) | settings
        light = LocalLight.from_data(dict(studio=data))
        result = patch.copy()
        if light:
            light.apply(result, 0, 0, *result.shape[1::-1])
        return result

    def test_studio_lamp_temperatures_and_legacy_recipes(self):
        surface = np.full((151,151,3), .18, 'f')
        neutral = self._lit(surface)
        np.testing.assert_array_equal(neutral, self._lit(surface, key_temperature=5600,
            rim_temperature=5600, key_gel_hue=270, rim_gel_hue=60))
        warm = self._lit(surface, key_temperature=3000)
        cool = self._lit(surface, rim_temperature=10500)
        both = self._lit(surface, key_temperature=3000, rim_temperature=10500)
        self.assertGreater(both[75,43,0], both[75,43,2]*1.8)
        self.assertGreater(both[75,125,2], both[75,125,0]*1.2)
        np.testing.assert_array_equal(warm[75,43], both[75,43])
        np.testing.assert_array_equal(cool[75,125], both[75,125])
        np.testing.assert_array_equal(neutral[0,0], both[0,0])
        np.testing.assert_allclose(both @ LUMA, neutral @ LUMA, atol=2e-7)
        np.testing.assert_array_equal(self._lit(surface, rim=0),
            self._lit(surface, rim=0, rim_temperature=9000, rim_gel_strength=100))
        np.testing.assert_array_equal(surface, self._lit(surface, amount=0,
            key_temperature=2000, rim_temperature=12000, key_gel_strength=100))

    def test_gels_depend_on_surface_and_mix_in_linear_light(self):
        def paint(rgb, **settings):
            surface = np.full((1, 1, 3), rgb, 'f')
            return self._lit(surface, x=.7, y=.5, rim=0, **settings)[0,0]
        red = dict(key_gel_hue=0, key_gel_strength=100)
        blue = dict(key_gel_hue=240, key_gel_strength=100)
        for color, match, opposite in [((.35,.018,.01),red,blue), ((.02,.01,.5),blue,red)]:
            self.assertGreater(paint(color, **match) @ LUMA, 2 * (paint(color, **opposite) @ LUMA))
        np.testing.assert_array_equal(paint((0.,0.,0.), **blue), np.zeros(3))
        np.testing.assert_array_equal(paint((.1,.2,.3), **red),
                                      paint((.1,.2,.3),key_gel_hue=360,key_gel_strength=100))
        self.assertLess(paint((.18,)*3,key_temperature=2500,**blue)[2], paint((.18,)*3,**blue)[2])
        surface = np.full((151,151,3), .18, 'f')
        base = dict(rim_angle=180, rim_softness=95)
        rim = dict(rim_gel_hue=240, rim_gel_strength=100)
        neutral = self._lit(surface, **base)
        key_only = self._lit(surface, **base, **red)
        rim_only = self._lit(surface, **base, **rim)
        together = self._lit(surface, **base, **red, **rim)
        self.assertTrue(np.any((key_only[:,:,0] > neutral[:,:,0]+.01) &
                               (rim_only[:,:,2] > neutral[:,:,2]+.01)))
        np.testing.assert_allclose(together, key_only + rim_only - neutral, atol=2e-7)
        rotated = self._lit(surface, **(base | red | rim | dict(key_angle=90,rim_angle=-90)))
        np.testing.assert_allclose(rotated, np.rot90(together,-1), atol=2e-6)

    def test_studio_gel_infrared_and_mono(self):
        src = np.full((64,96,3), (.13,.17,.18), 'f')
        neutral = dict(amount=85, style='softbox', rim=45)
        colored = neutral | dict(key_gel_hue=0, key_gel_strength=100, rim_temperature=12000)
        light = LocalLight.from_data(dict(studio=colored))
        ir, ref = src.copy(), src.copy()
        fields = {}
        g = light.apply(ir,0,0,96,64,infrared=True,ir_color=fields)
        expected = LocalLight.from_data(dict(studio=neutral)).apply(ref,0,0,96,64,infrared=True)
        np.testing.assert_array_equal(g,expected)
        np.testing.assert_array_equal(ir,ref)
        self.assertFalse(np.array_equal(light.finish_ir(ir.copy(),fields),ref))
        for stock in ('ir590mono', 'trix400'):
            out = render(src.copy(), Adjustments(stock=stock, grain=0), 0., 60.,
                         (0,0), 7, lighting=light, xe1_ir=stock=='ir590mono')
            self.assertTrue(np.isfinite(out).all())
            np.testing.assert_allclose(out[...,0], out[...,2], atol=2e-6)

    def test_studio_color_validation(self):
        for light in ('key','rim'):
            for field, lo, hi in [('temperature',2000,12000),('gel_hue',0,360),('gel_strength',0,100)]:
                key = light+'_'+field
                for value in (lo-1,hi+1,False,None,'90',float('nan'),float('inf')):
                    with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                        LocalLight.from_data(dict(studio={key:value}))

    def test_rotated_studio_native_detail_and_emulsion_parity(self):
        pixels=np.random.default_rng(43).integers(2000,62000,(450,4096,3),dtype=np.uint16)
        frame=Frame(pixels,1.7,'Studio band',100,3,0.)
        settings=Adjustments(stock='portra400',emulsion='auto',film_scale='35mm')
        light=LocalLight.from_data(dict(studio=dict(amount=85,style='softbox',angle=27,
            key_angle=98,rim_angle=-71,key_softness=13,rim_softness=83,rx=.22,ry=.47,fill=25,rim=52,
            key_temperature=3200,rim_temperature=10500,key_gel_hue=35,key_gel_strength=20,
            rim_gel_hue=212,rim_gel_strength=75)))
        full=frame.photo(settings,tiff=True,lighting=light)
        np.testing.assert_array_equal(full,frame.photo(replace(settings,emulsion='full'),tiff=True,lighting=light))
        detail=frame.photo(settings,tiff=True,preview=True,detail=(.5,390/450,320,100),lighting=light)
        np.testing.assert_allclose(detail,full[340:440,1888:2208],atol=1,rtol=0)

    def test_jpeg_proof_matches_export_without_saving(self):
        params = dict(self.edit, quality=81, intent='phone', amount=2, preset='square')
        proof, mime, hdr = self.lib.process(params, True, render_proof=True)
        self.assertEqual(mime, 'image/jpeg')
        self.assertEqual(hdr['X-Output'], '1080 x 1080')
        self.assertFalse((self.root / 'Developed').exists())
        saved = Path(self.lib.process(params, True)['path'])
        self.assertEqual(proof, saved.read_bytes())
        self.assertIn('-phone', saved.name)
        self.assertNotEqual(proof, self.lib.process(dict(params, amount=0), True, render_proof=True)[0])

    def test_tiff_display_conversion_density_and_virtual_copy(self):
        lib = self.lib
        key = lib.sessions.handle('virtual-copy', dict(id=lib.current))['current']
        params = dict(self.edit, id=key, format='tiff', intent='matte', long_inches=12,
                      distance_inches=30, amount=2)
        proof, mime, _ = lib.process(params, True, render_proof=True)
        self.assertEqual(mime, 'image/png')
        dest = Path(lib.process(params, True)['path'])
        self.assertIn('photo-copy-1-', dest.name)
        pixels = tifffile.imread(dest)
        self.assertEqual(pixels.dtype, np.uint16)
        with Image.open(io.BytesIO(proof)) as img, Image.open(dest) as saved:
            self.assertEqual(img.size, saved.size)
            self.assertEqual(round(max(img.size)/12), saved.info['dpi'][0])
            np.testing.assert_array_equal(np.array(img), display_rgb(pixels))

    def test_proof_overlays_and_repair_cache_switch(self):
        process = lambda **kwargs: self.lib.process({**self.edit, **kwargs}, False)
        original, headers = process()
        self.assertIn('X-Repair-Sources', headers)
        self.assertNotEqual(process(repairs=[])[0], original)
        self.assertEqual(process()[0], original)
        for group in ('studio','brush','repairs'):
            diff = process(difference=group)[0]
            self.assertGreater(np.asarray(Image.open(io.BytesIO(diff))).max(), 20)
        self.assertNotEqual(process(show_brush=0)[0], original)
        self.assertEqual(process()[0], original)
        _, headers = process(view='detail', x=0, y=0, detailWidth=142, detailHeight=105)
        self.assertEqual(headers['X-Detail-Rect'], '0 0 142 105')
        for bad in (dict(intent='screen2'), dict(amount=10), dict(long_inches=-2)):
            with self.assertRaises(ValueError):
                process(**bad)
