"""Source-pixel retouching, manual dust removal and sensor transfer."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image
import rawpy

from repairs import active_sensor, map_dust, parse_repairs, raf_identity, repair_pixels, sensor_info


class RepairTests(unittest.TestCase):
    spot = dict(kind='dust', x=.25, y=.6, r=.05)

    def test_validation_and_immutable_cache_key(self):
        self.assertEqual(hash(parse_repairs([self.spot])), hash(parse_repairs([dict(self.spot)])))
        for overrides in (dict(x=True), dict(enabled=1), dict(y=-.1), dict(r=0),
                          dict(r=.16), dict(x=float('nan')), dict(opacity=-1),
                          dict(feather=101), dict(kind='paint'), dict(sx=.1),
                          dict(sy=.1, sx=2), dict(stray=1)):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                parse_repairs([dict(self.spot, **overrides)])
        for spots in (None, [None], [{}], [self.spot]*257):
            with self.assertRaises(ValueError):
                parse_repairs(spots)

    def test_clone_exact_opacity_and_original_donors(self):
        pixels = np.random.default_rng(200).integers(0, 65536, (100, 200, 3), dtype='uint16')
        original = pixels.copy()
        first = dict(self.spot, kind='clone', sx=.5, sy=.5, feather=0)
        second = dict(first, x=.75, sx=.25, sy=.6, opacity=50)
        out, handles = repair_pixels(pixels, parse_repairs([first, second]))
        np.testing.assert_array_equal(pixels, original)
        np.testing.assert_array_equal(out[57:64, 47:54], pixels[47:54, 97:104])
        np.testing.assert_array_equal(out[60, 150], np.rint(pixels[60, [50, 150]].mean(axis=0)))
        np.testing.assert_array_equal(out[:, :40], pixels[:, :40])
        self.assertEqual(handles, [[100.5/200, .505], [50.5/200, .605]])
        for override in (dict(enabled=False), dict(opacity=0)):
            off, _ = repair_pixels(pixels, parse_repairs([dict(first, **override)]))
            np.testing.assert_array_equal(off, pixels)

    def test_heal_follows_skin_gradient_and_preserves_pore_texture(self):
        rng = np.random.default_rng(53)
        y, x = np.mgrid[:180, :320]
        base = (20000 + 14*x - 21*y + .19*x*x)[..., None] * [1.35, 1., .78]
        clean = (base + rng.normal(0, 260, base.shape)).astype('uint16')
        photo = clean.copy()
        mark = ((x-80)**2 + (y-108)**2) < 6**2
        photo[mark] = [35000, 8500, 8000]
        spot = dict(self.spot, kind='heal', r=.08, sx=.75, sy=.42)
        result, _ = repair_pixels(photo, parse_repairs([spot]))
        error = result[mark] - base[mark]
        self.assertLess(abs(error.mean()), 200.)
        self.assertGreater(error.std(), 180.)
        self.assertLess(error.std(), 380.)
        np.testing.assert_array_equal(result[:, :65], clean[:, :65])
        half, _ = repair_pixels(photo, parse_repairs([dict(spot, opacity=50)]))
        np.testing.assert_allclose(half[mark], .5*result[mark]+.5*photo[mark], atol=1.)

    def test_auto_donors_avoid_other_dirt_and_cover_edges(self):
        pixels = np.full((128, 256, 3), 35000, dtype='uint16')
        spots = []
        for x, y in ((0, 0), (255, 127), (120, 60), (140, 60)):
            pixels[y, x] = 0
            spots.append(dict(self.spot, x=x/255, y=y/127, r=8/128))
        result, handles = repair_pixels(pixels, parse_repairs(spots))
        self.assertEqual(len(handles), 4)
        np.testing.assert_array_equal(result, 35000)
        for x, y in handles:
            for spot in spots:
                self.assertGreaterEqual(np.hypot((x-spot['x'])*256, (y-spot['y'])*128), 15)

    def test_sensor_orientation_and_compatibility(self):
        sizes = SimpleNamespace(crop_left_margin=30, crop_top_margin=12, crop_width=4894,
                                crop_height=3264, top_margin=4, left_margin=6,
                                raw_height=3320, raw_width=5120, flip=0)
        camera = active_sensor(sizes, 'X-E1', 'body1', 4952, 3288)
        self.assertEqual((camera['left'], camera['top'], camera['width']), (35, 16, 4896))
        spot = dict(self.spot, sx=.2, sy=.3)
        for flip, xy in [(0, (.25, .6)), (3, (.75, .4)), (5, (.6, .75)), (6, (.4, .25))]:
            target = dict(camera, flip=flip)
            mapped, = map_dust([spot, dict(spot, kind='heal')], camera, target)
            self.assertEqual((mapped['x'], mapped['y']), xy)
            self.assertEqual((mapped['sx'], mapped['sy']), (None, None))
            back, = map_dust([mapped], target, camera)
            self.assertEqual((back['x'], back['y'], back['r']), (.25, .6, .05))
        for field in ('flip', 'width', 'height', 'top', 'left', 'raw_width', 'raw_height', 'body', 'camera'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                map_dust([spot], camera, dict(camera, **{field: 999}))
        with self.assertRaises(ValueError):
            sensor_info('photo.jpg')
        with self.assertRaises(ValueError):
            map_dust([spot], None, camera)

    def test_raw_sensor_offsets_and_dust_identity(self):
        sizes = SimpleNamespace(crop_left_margin=168, crop_top_margin=108, crop_width=6000,
                                crop_height=4000, top_margin=96, left_margin=154, width=6022,
                                height=4024, raw_height=4192, raw_width=6312, flip=5)
        with TemporaryDirectory() as temp, patch('repairs.rawpy.RawPy') as decoder:
            path = Path(temp) / 'portrait.NEF'
            raw = decoder.return_value.__enter__.return_value
            raw.sizes = sizes
            exif = Image.Exif()
            exif[272] = 'Camera A'
            for serial in ('', '000000', '123456'):
                exif[34665] = {34855: 65535, 34867: 102400, 42033: serial}
                path.write_bytes(exif.tobytes()[6:])
                if serial != '123456':
                    with self.assertRaisesRegex(ValueError, 'camera body'):
                        sensor_info(path)
                    continue
                camera, iso, body = raf_identity(raw, path)
                self.assertEqual((camera, iso), ('Camera A', 102400))
                self.assertEqual(len(body), 64)
                area = sensor_info(path)
                self.assertEqual((area['left'], area['top'], area['width'], area['height']),
                                 (168, 108, 6000, 4000))
                self.assertEqual(area, active_sensor(sizes, camera, body, 6022, 4024, raf=False))
                sizes.crop_width = 8000
                full = sensor_info(path)
                self.assertEqual((full['left'], full['top'], full['width'], full['height']),
                                 (154, 96, 6022, 4024))
            raw.extract_thumb.assert_not_called()
            raw.unpack.assert_not_called()

    def test_raw_missing_or_placeholder_metadata(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'frame.arw'
            exif = Image.Exif()
            exif[272] = 'MODEL-NAME'
            path.write_bytes(exif.tobytes()[6:])
            jpg = io.BytesIO()
            exif[271], exif[272], exif[34665] = 'Sony', 'ILCE-7M4', {34855: 500}
            Image.new('RGB', (8, 8)).save(jpg, format='JPEG', exif=exif)
            thumb = SimpleNamespace(format=rawpy.ThumbFormat.JPEG, data=jpg.getvalue())
            raw = SimpleNamespace(extract_thumb=lambda: thumb)
            self.assertEqual(raf_identity(raw, path), ('Sony ILCE-7M4', 500, None))
            thumb.format = rawpy.ThumbFormat.BITMAP
            self.assertEqual(raf_identity(raw, path), ('ARW RAW', 0, None))
