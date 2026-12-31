"""Folder preview tests using generated images and small synthetic RAF headers."""
import io
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageOps
import rawpy

from browse_preview import preview
from imaging import encode, save_photo


def jpeg(size, color, exif=b''):
    out = io.BytesIO()
    Image.new('RGB', size, color).save(out, format='JPEG', exif=exif)
    return out.getvalue()


def raf(data, start=148, count=None):
    header = bytearray(148)
    header[:16] = b'FUJIFILMCCD-RAW '
    struct.pack_into('>II', header, 84, start, len(data) if count is None else count)
    return header + data


def decoded(data):
    with Image.open(io.BytesIO(data), formats=['JPEG']) as image:
        return ImageOps.exif_transpose(image)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.raf = self.folder / 'X-E1 test.RAF'

    def test_direct_jpeg_and_embedded_thumbnail(self):
        # TIFF IFD0 has an orientation tag. IFD1 points to a deliberately
        # different thumbnail, proving the strip can skip the big JPEG.
        tiny = jpeg((160, 120), 'red')
        exif = (b'Exif\0\0II' + struct.pack('<HIH', 42, 8, 1)
                + struct.pack('<HHII', 274, 3, 1, 8) + struct.pack('<IH', 26, 2)
                + struct.pack('<HHII', 513, 4, 1, 56)
                + struct.pack('<HHII', 514, 4, 1, len(tiny)) + bytes(4) + tiny)
        camera = jpeg((800, 600), 'blue', exif)
        source = raf(camera) + b'raw data'
        self.raf.write_bytes(source)
        with patch('browse_preview.rawpy.imread', side_effect=AssertionError):
            data, label = preview(self.raf, False)
            self.assertEqual(label, 'Camera preview')
            self.assertEqual(data, camera)
            self.assertEqual(decoded(data).size, (600, 800))
            thumb = decoded(preview(self.raf, True)[0])
            self.assertEqual(thumb.size, (120, 160))
            self.assertGreater(thumb.getpixel((20, 20))[0], 240)
        self.assertEqual(self.raf.read_bytes(), source)
        self.assertEqual(list(self.folder.iterdir()), [self.raf])

    def test_without_exif_and_large_jpeg(self):
        self.raf.write_bytes(raf(jpeg((6144, 384), 'purple')))
        with patch('browse_preview.rawpy.imread', side_effect=AssertionError):
            self.assertEqual(decoded(preview(self.raf, True)[0]).size, (208, 13))
            self.assertEqual(decoded(preview(self.raf, False)[0]).size, (5120, 320))

    def test_adobe_rgb_camera_jpeg_without_profile(self):
        exif = Image.Exif()
        exif[34665] = {40961: 65535, 40965: {1: 'R03'}}
        self.raf.write_bytes(raf(jpeg((320, 240), (150, 90, 35), exif)))
        for thumb in (True, False):
            data, label = preview(self.raf, thumb)
            self.assertEqual(label, 'Camera preview')
            np.testing.assert_allclose(decoded(data).getpixel((0, 0)), [168, 91, 23], atol=4)

    def test_bad_preview_tries_half_size_raw(self):
        with patch('browse_preview.rawpy.imread') as load:
            raw = load.return_value.__enter__.return_value
            raw.postprocess.return_value = np.zeros((250, 500, 3), dtype='uint8')
            for contents in (b'bad', raf(b'bad jpeg'), raf(b'bad', count=0xffffffff),
                             raf(b'bad!', start=0xffffffff), raf(jpeg((10, 20), 'blue')[:-2])):
                self.raf.write_bytes(contents)
                data, label = preview(self.raf, False)
                self.assertEqual(label, 'RAW conversion')
                self.assertEqual(decoded(data).size, (500, 250))
                raw.postprocess.assert_called_with(use_camera_wb=True, half_size=True)

    def test_raw_jpeg_orientation_is_applied_once(self):
        for suffix, size, exif_orientation in [
                ('.Cr3', (800, 400), None), ('.NEF', (800, 400), 1),
                ('.arw', (800, 400), 6), ('.DNG', (400, 800), 1)]:
            with self.subTest(suffix=suffix), patch('browse_preview.rawpy.imread') as load:
                raw = load.return_value.__enter__.return_value
                raw.sizes = SimpleNamespace(width=6000, height=3000, flip=6)
                exif = Image.Exif()
                if exif_orientation:
                    exif[274] = exif_orientation
                raw.extract_thumb.return_value = rawpy.Thumbnail(
                    rawpy.ThumbFormat.JPEG, jpeg(size, 'blue', exif))
                path = self.raf.with_suffix(suffix)
                data, label = preview(path, False)
                self.assertEqual(label, 'Camera preview')
                self.assertEqual(decoded(data).size, (400, 800))
                self.assertEqual(decoded(preview(path, True)[0]).size, (104, 208))
                raw.postprocess.assert_not_called()

    def test_raw_bitmap_and_missing_thumbnail(self):
        with patch('browse_preview.rawpy.imread') as load:
            raw = load.return_value.__enter__.return_value
            raw.sizes = SimpleNamespace(width=2000, height=1000, flip=5)
            bitmap = np.zeros((100, 200, 3), dtype='uint8')
            bitmap[:, :100, 0] = 255
            raw.extract_thumb.return_value = rawpy.Thumbnail(rawpy.ThumbFormat.BITMAP, bitmap)
            path = self.raf.with_suffix('.NEF')
            image = decoded(preview(path, False)[0])
            self.assertEqual(image.size, (100, 200))
            self.assertGreater(image.getpixel((50, 170))[0], 240)
            raw.extract_thumb.side_effect = rawpy.LibRawNoThumbnailError()
            raw.postprocess.return_value = bitmap
            data, label = preview(path, False)
            self.assertEqual(label, 'RAW conversion')
            self.assertEqual(decoded(data).size, (200, 100))
            raw.postprocess.assert_called_once_with(use_camera_wb=True, half_size=True)

    def test_rendered_files_including_prophoto(self):
        rgb = np.full((128, 256, 3), (.4, .17, .06), dtype='f')
        expected = encode(rgb, False)
        save_photo(encode(rgb, True), self.folder, 'swatch', 'tiff', 95)
        for ext in ('.jpeg', '.PNG', '.tiff'):
            Image.fromarray(expected).save(self.folder / ('swatch' + ext))
        for path in self.folder.iterdir():
            with self.subTest(path=path):
                for thumb, size in ((True, (208, 104)), (False, (256, 128))):
                    data, label = preview(path, thumb)
                    self.assertEqual(label, 'Original')
                    image = decoded(data)
                    self.assertEqual(image.size, size)
                    np.testing.assert_allclose(image.getpixel((0, 0)), expected[0, 0], atol=4)


if __name__ == '__main__':
    unittest.main()
