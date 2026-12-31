"""Color calibration tests with small synthetic, oriented RAF previews."""
import io
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import rawpy

from camera_look import fit_camera
from imaging import Frame, encode
from portra import Adjustments


class CameraLookTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'Frame.RAF'
        y, x = np.indices((300, 400), dtype='f')
        self.linear = np.stack([x / 400., y / 300., (x + y) / 700.], axis=-1)
        self.clean = encode(self.linear, False)

    def fit(self, target):
        # Simulate an in-camera aspect crop with EXIF rotation.
        cropped = Image.fromarray(target[:, 50:350]).transpose(Image.Transpose.ROTATE_90)
        exif = Image.Exif()
        exif[274] = 6
        output = io.BytesIO()
        cropped.save(output, 'JPEG', exif=exif, quality=97, subsampling=0)
        data = output.getvalue()
        header = b'FUJIFILMCCD-RAW'.ljust(84, b'\0') + struct.pack('>II', 92, len(data))
        self.path.write_bytes(header + data)
        return fit_camera(self.path, self.clean)

    def test_tone_match_and_native_crop(self):
        target = np.rint(self.clean * [.71, .82, .74] + [5, 4, 1]).astype('uint8')
        look = self.fit(target)
        result = look.apply(self.linear)
        self.assertEqual(result.dtype, np.float32)
        self.assertTrue(np.isfinite(result).all())
        delta = np.abs(encode(result, False).astype(int) - target)
        self.assertLess(delta[:, 50:350].mean(), 2)
        # The same transform applies everywhere, including outside the
        # camera crop and across the boundaries of independently drawn bands.
        original = self.path.with_suffix('.png')
        Image.fromarray(self.clean).save(original)
        frame = Frame.open(original)
        s = Adjustments(strength=0, grain=0)
        full = frame.photo(s, tiff=True, camera_look=look)
        crop = frame.photo(s, tiff=True, camera_look=look, detail=(0., .5, 100, 80))
        np.testing.assert_array_equal(crop, full[110:190, :100])
        np.testing.assert_array_equal(frame.photo(s, before=True, camera_look=look),
                                      frame.photo(s, before=True))

    def test_color_to_monochrome_and_highlight_headroom(self):
        gray = np.clip(self.clean @ [.35, .75, .15], 0., 255.).astype('uint8')
        look = self.fit(np.repeat(gray[..., None], 3, axis=-1))
        result = look.apply(self.linear)
        self.assertEqual(np.ptp(result, axis=-1).max(), 0.)
        ramp = np.linspace(.8, 3.5, 128, dtype='f')
        output = look.apply(np.repeat(ramp[None, :, None], 3, axis=-1))
        self.assertTrue(np.all(np.diff(output, axis=1) > 0))
        self.assertLessEqual(output.max(), 1.)

    def test_no_embedded_preview(self):
        self.path.write_bytes(b'FUJIFILMCCD-RAW' + bytes(256))
        with self.assertRaisesRegex(ValueError, 'embedded JPEG'):
            fit_camera(self.path, self.clean)

    def test_non_fuji_camera_look_requires_a_true_preview(self):
        path = self.path.with_suffix('.ARW')
        with patch('browse_preview.rawpy.imread') as load:
            raw = load.return_value.__enter__.return_value
            raw.sizes.width, raw.sizes.height, raw.sizes.flip = 400, 300, 0
            raw.extract_thumb.return_value = rawpy.Thumbnail(rawpy.ThumbFormat.BITMAP, self.clean)
            look = fit_camera(path, self.clean)
            self.assertTrue(np.isfinite(look.apply(self.linear)).all())
            raw.extract_thumb.side_effect = rawpy.LibRawNoThumbnailError()
            with self.assertRaisesRegex(ValueError, 'Clean RAW'):
                fit_camera(path, self.clean)
            raw.postprocess.assert_not_called()


if __name__ == '__main__':
    unittest.main()
