"""Crop geometry, one-pass rotation and preview/export integration."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from app import Library
from straighten import Crop, crop_box, crop_size, parse_crop, rotate


class CropTests(unittest.TestCase):
    def test_validate(self):
        self.assertIsNone(parse_crop(None))
        data = dict(x=.6, y=.1, w=.4, h=.9)
        self.assertEqual(parse_crop(data), Crop(.6, .1, .4, .9))
        for bad in [[], False, {}, 'crop', dict(data, x=True), dict(data, w=0),
                    dict(data, x=.61), dict(data, y=-1), dict(data, h=1),
                    dict(data, w=float('nan')), dict(data, h=float('inf')),
                    dict(data, ratio='9:0'), dict(data, ratio=[])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_crop(bad)

    def test_unrotated_is_exact_source_slice(self):
        src = np.random.default_rng(5).integers(0, 65536, (300,400,3), dtype=np.uint16)
        out = rotate(src, 0, Crop(.075, .2, .25, .6))
        self.assertTrue(np.shares_memory(src, out))
        np.testing.assert_array_equal(out, src[60:240,30:130])
        self.assertEqual(crop_box(400, 300, 0, Crop(.7, .5, .3, .5)), (280,150,120,150))

    def test_orientation_swap_and_exact_locked_dimensions(self):
        portrait = Crop(0,0,1,1,'3:4')
        landscape = Crop(0,0,1,1,'4:3')
        self.assertEqual(crop_box(8256,6192,0,portrait), (1806,0,4644,6192))
        self.assertEqual(crop_box(6192,8256,0,landscape), (0,1806,6192,4644))
        self.assertEqual(crop_box(6192,8256,0,portrait), (0,0,6192,8256))
        self.assertEqual(crop_box(8256,6192,0,Crop(0,0,1,1,'4:5')), (1652,1,4952,6190))
        self.assertEqual(crop_box(320,180,0,Crop(.5,0,.5,1,'original')), (160,45,160,90))
        with self.assertRaises(ValueError):
            crop_box(4,3,0,portrait)

    def test_off_center_crop_matches_full_straightening(self):
        src = np.random.default_rng(9).integers(0, 65536, (1401,2175,3), dtype=np.uint16)
        height,width = src.shape[:2]
        for angle in (-15, -.01, 3.18, 15):
            full = rotate(src,angle)
            sw,sh = crop_size(width,height,angle)
            for crop in (Crop(.2,.02,.8,.97), Crop(.05,.21,.33,.65,'3:4'),
                         Crop(0,0,.85,.9,'16:9')):
                with self.subTest(angle=angle,crop=crop):
                    x,y,w,h = crop_box(width,height,angle,crop)
                    self.assertTrue(0 <= x < x+w <= sw and 0 <= y < y+h <= sh)
                    cropped = rotate(src, angle, crop)
                    self.assertEqual(cropped.shape, (h,w,3))
                    diff = cropped.astype('i4') - full[y:y+h,x:x+w]
                    self.assertLessEqual(np.abs(diff).max(),1)

    def test_preview_cache_export_and_reset(self):
        with TemporaryDirectory() as td:
            path = Path(td)/'photo.png'
            source = np.zeros((300,400,3), dtype='u1')
            source[:, :200, 0] = 225
            source[:, 200:, 1] = 225
            Image.fromarray(source).save(path)
            lib = Library([path], Path(td)/'scratch')
            args = dict(id=lib.current, base='clean', format='jpeg', view='fit',
                        crop=dict(x=0,y=0,w=.5,h=1,ratio='free'))
            _, meta = lib.process(args,False)
            self.assertEqual(meta['X-Size'], '400 x 300')
            self.assertEqual(meta['X-Content'], '200 x 300')
            first = lib.rotated[1]
            self.assertTrue((first.pixels[...,0] > first.pixels[...,1]).all())
            args['crop']['x'] = .5
            dest = lib.process(args,True)
            self.assertIsNot(lib.rotated[1], first)
            with Image.open(dest['path']) as out:
                self.assertEqual(out.size,(200,300))
                r,g,_ = out.getpixel((5,5))
                self.assertGreater(g,r)
            _, meta = lib.process(dict(args,preset='instagram45'),False)
            self.assertEqual(meta['X-Output'],'1080 x 1350')
            self.assertEqual(meta['X-Content'],'200 x 300')
            _, meta = lib.process(dict(args,crop=None),False)
            self.assertEqual(meta['X-Content'],'400 x 300')


if __name__ == '__main__':
    unittest.main()
