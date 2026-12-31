"""Reference photos are temporary, profile-aware and always re-encoded."""
import io
import json
import struct
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, features
import rawpy
import tifffile

from imaging import ROMM, SRGB, encode
from references import describe_preview, reference_preview


def saved(image, fmt='JPEG', **options):
    output = io.BytesIO()
    image.save(output, fmt, **options)
    return output.getvalue()


def raf(camera):
    header = bytearray(148)
    header[:16] = b'FUJIFILMCCD-RAW '
    struct.pack_into('>II', header, 84, len(header), len(camera))
    return bytes(header) + camera + b'private sensor data'


class ReferenceTests(unittest.TestCase):
    def test_orientation_and_metadata_are_handled_before_sharing(self):
        source = Image.new('RGB', (1400, 700), 'red')
        source.paste('blue', (700, 0, 1400, 700))
        tags = Image.Exif()
        tags[274], tags[270], tags[315] = 6, 'private caption', 'private artist'
        jpeg = saved(source, exif=tags, icc_profile=SRGB.tobytes(), comment=b'private comment')
        for content, suffix in ((jpeg, '.Jpg'), (raf(jpeg), '.RAF')):
            with self.subTest(suffix=suffix), patch('references.rawpy.imread', side_effect=AssertionError):
                preview = reference_preview(content, suffix)
                self.assertNotIn(b'private', preview)
                with Image.open(io.BytesIO(preview)) as result:
                    self.assertEqual((result.format, result.mode, result.size), ('JPEG', 'RGB', (480, 960)))
                    self.assertFalse(result.getexif())
                    self.assertFalse(set(result.info) & {'comment','exif','xmp','icc_profile'})
                    self.assertGreater(result.getpixel((240, 200))[0], 240)
                    self.assertGreater(result.getpixel((240, 700))[2], 240)

    def test_small_jpeg_is_never_passed_through_or_enlarged(self):
        source = saved(Image.new('RGB', (100, 50), 'blue'), comment=b'private')
        jpeg = reference_preview(source, '.jpeg')
        self.assertNotIn(b'private', jpeg)
        self.assertEqual(describe_preview(jpeg)['size'], [100, 50])

    def test_missing_embedded_raf_uses_half_size_raw_without_file_io(self):
        with patch('references.rawpy.imread') as reader:
            raw = reader.return_value.__enter__.return_value
            raw.sizes.width = 2000
            raw.sizes.height = 1200
            raw.postprocess.return_value = np.zeros((600, 1000, 3), dtype='uint8')
            jpeg = reference_preview(raf(b'bad!'), '.raf')
            self.assertIsInstance(reader.call_args.args[0], io.BytesIO)
            self.assertTrue(raw.postprocess.call_args.kwargs['half_size'])
            self.assertEqual(describe_preview(jpeg)['size'], [960, 576])

    def test_non_fuji_reference_prefers_an_oriented_metadata_free_camera_preview(self):
        with patch('references.rawpy.imread') as reader:
            raw = reader.return_value.__enter__.return_value
            raw.sizes.width, raw.sizes.height, raw.sizes.flip = 2000, 1000, 6
            data = saved(Image.new('RGB', (1200, 600), 'blue'), comment=b'private')
            raw.extract_thumb.return_value = rawpy.Thumbnail(rawpy.ThumbFormat.JPEG, data)
            jpeg = reference_preview(b'camera input', '.CR3')
            self.assertIsInstance(reader.call_args.args[0], io.BytesIO)
            self.assertNotIn(b'private', jpeg)
            self.assertEqual(describe_preview(jpeg)['size'], [480, 960])
            raw.postprocess.assert_not_called()
            raw.extract_thumb.side_effect = rawpy.LibRawNoThumbnailError()
            raw.postprocess.return_value = np.zeros((1000, 500, 3), dtype='uint8')
            jpeg = reference_preview(b'camera input', '.NEF')
            self.assertTrue(raw.postprocess.call_args.kwargs['half_size'])
            self.assertEqual(describe_preview(jpeg)['size'], [480, 960])

    def test_prophoto_tiff_and_adobe_jpeg_conversion(self):
        pixels = np.full((80, 240, 3), (.43, .17, .05), dtype='f')
        out = io.BytesIO()
        tifffile.imwrite(out, encode(pixels, True), iccprofile=ROMM, photometric='rgb')
        tiff = reference_preview(out.getvalue(), '.tiff')
        np.testing.assert_allclose(describe_preview(tiff)['dark_mid_bright_rgb'][1],
                                   encode(pixels, False)[0, 0], atol=5)
        tags = Image.Exif()
        tags[34665] = {40961: 65535, 40965: {1: 'R03'}}
        src = saved(Image.new('RGB', (64, 64), (150, 90, 35)), exif=tags)
        preview = reference_preview(src, '.jpg')
        np.testing.assert_allclose(describe_preview(preview)['dark_mid_bright_rgb'][1],
                                   (168, 91, 23), atol=5)

    def test_alpha_png_and_webp(self):
        for fmt in ('PNG', 'WEBP'):
            if fmt=='WEBP' and not features.check('webp'):
                continue
            with self.subTest(fmt=fmt):
                source = saved(Image.new('RGBA', (77, 21), (255, 17, 31, 0)), fmt)
                stats = describe_preview(reference_preview(source, '.' + fmt.lower()))
                self.assertEqual(stats['size'], [77, 21])
                self.assertEqual(stats['dark_mid_bright_rgb'][1], [128]*3)

    def test_wrong_inputs_are_rejected_before_returning_any_data(self):
        fixture = saved(Image.new('RGB', (20, 30), 'white'), 'PNG')
        for data, suffix in [(b'', '.jpg'), (b'broken', '.jpg'), (b'broken', '.raf'),
                             (fixture, '.jpg'), (fixture, 'private-file.png'), (fixture, '.exe')]:
            with self.subTest(suffix=suffix), self.assertRaises(ValueError) as caught:
                reference_preview(data, suffix)
            self.assertNotIn('private-file', str(caught.exception))
        with patch('references.MAX_REFERENCE_BYTES', 1), self.assertRaises(ValueError):
            reference_preview(fixture, '.png')
        with self.assertRaises(ValueError):
            describe_preview(fixture)

    def test_scene_and_region_stats_have_consistent_units_and_coordinates(self):
        rgb = np.repeat(np.array([[20, 50, 80], [90, 120, 150], [180, 210, 240]],
                                 dtype='uint8')[:, :, None], 3, axis=2)
        source = saved(Image.fromarray(np.repeat(np.repeat(rgb, 80, axis=0), 80, axis=1)), 'PNG')
        stats = describe_preview(reference_preview(source, '.png'))
        self.assertLess(len(json.dumps(stats, allow_nan=False)), 1500)
        np.testing.assert_allclose(stats['luma_grid_3x3'], rgb[:, :, 0], atol=1)
        np.testing.assert_allclose(stats['rgb_grid_3x3'], rgb, atol=1)
        np.testing.assert_allclose(stats['luma_p05_p50_p95'], [20, 120, 240], atol=1)
        self.assertEqual(stats['chroma_p50_p90'], [0, 0])
        self.assertAlmostEqual(stats['dark_frac_lt64'], 2/9, places=3)
        self.assertAlmostEqual(stats['bright_frac_ge192'], 2/9, places=3)
        tiny = describe_preview(saved(Image.new('RGB', (1, 1), 'black')))
        self.assertIsNone(tiny['luma_grid_3x3'][2][2])
        self.assertEqual(tiny['dark_mid_bright_rgb'], [[0, 0, 0], None, None])
        json.dumps(tiny, allow_nan=False)


if __name__ == '__main__':
    unittest.main()
