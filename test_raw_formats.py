"""Camera compatibility checks. No external samples or network needed."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import rawpy

from app import Library
from imaging import Frame
from raw_formats import PHOTO_FILTER, RAW_FORMATS, is_raw


class RawFormatsTests(unittest.TestCase):
    def test_mixed_folder_open_and_virtual_copy(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            folder = root / 'photos'
            folder.mkdir()
            for ext in RAW_FORMATS | {'.jpg', '.xmp'}:
                (folder / ('Image' + ext.upper())).touch()
            with patch('rawpy.imread', side_effect=AssertionError('Unexpected RAW decode')):
                photos = Library([folder], root / 'tmp', preference=root / 'prefs.json')
                state = photos.state(initial=True)
                files = state['browser']['files']
                self.assertEqual(set(state['rawFormats']), RAW_FORMATS)
                self.assertEqual({Path(f['name']).suffix.lower() for f in files if f['raw']}, RAW_FORMATS)
                self.assertEqual(len(files), len(RAW_FORMATS) + 1)
                for f in files:
                    self.assertIn('*' + Path(f['name']).suffix.lower(), PHOTO_FILTER)
                    self.assertEqual(f['raw'], is_raw(f['name']))
                    photos.edit_browsed(f['id'])
                    self.assertEqual(photos.describe(f['id']).get('visibleOnly', False),
                                     f['raw'] and not f['name'].endswith('.RAF'))
                source = next(f for f in files if f['name'].endswith('.CR3'))
                photos.edit_browsed(source['id'])
                variant = photos.sessions.handle('virtual-copy', {'id': source['id']})
                copy = photos.describe(variant['current'])
                self.assertTrue(copy['raw'] and copy['visibleOnly'])
                self.assertFalse(copy['irDefault'])

    def test_fallback_balance_sensor_crop_and_rotation(self):
        for ext in ('.cr3', '.ARW', '.nef', '.DNG'):
            with self.subTest(ext=ext), patch('imaging.rawpy.imread') as load, \
                    patch('imaging.raf_identity', return_value=('Test body', 800, None)):
                raw = load.return_value.__enter__.return_value
                raw.sizes = SimpleNamespace(flip=6, raw_width=128, raw_height=80,
                    left_margin=4, top_margin=4, crop_left_margin=7, crop_top_margin=6,
                    crop_width=110, crop_height=64)
                raw.camera_whitebalance = [0, 0, float('nan'), 0]
                raw.daylight_whitebalance = [2, 1, 1.5, 1]
                raw.rgb_xyz_matrix = np.eye(3)
                raw.postprocess.return_value = np.arange(72 * 120 * 3, dtype=np.uint16).reshape(72, 120, 3)
                path = Path('sample' + ext)
                frame = Frame.open(path)
                self.assertTrue(frame.is_raw)
                self.assertEqual(frame.iso, 800)
                self.assertEqual(raw.postprocess.call_args.kwargs['user_wb'], [2, 1, 1.5, 1])
                self.assertFalse(raw.postprocess.call_args.kwargs['use_camera_wb'])
                np.testing.assert_array_equal(frame.pixels, np.rot90(raw.postprocess.return_value[2:66,3:113], -1))
                with self.assertRaisesRegex(ValueError, '590 nm'):
                    Frame.open(path, infrared=True)

    def test_unsupported_nef_gives_an_actionable_message(self):
        with patch('imaging.rawpy.imread', side_effect=rawpy.LibRawFileUnsupportedError()):
            with self.assertRaisesRegex(ValueError, 'lossless compressed NEF'):
                Frame.open(Path('test.NEF'))
