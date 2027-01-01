"""Check GPU selection and full-image fallback without requiring a GPU."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from gpu_manager import GpuManager
from portra import Adjustments


class GpuManagerTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / 'preferences' / 'gpu.json'
        self.manager = GpuManager(self.path)
        self.engine = SimpleNamespace(name='Example GPU', fingerprint='device/driver 1',
                                      benchmark=Mock(return_value=(100., 95., 1e-5)))
        self.probe = self.enterContext(patch('gpu_manager._new_engine', return_value=self.engine))
        self.frame = SimpleNamespace(pixels=SimpleNamespace(shape=(2000, 4000, 3)), photo=Mock())
        self.settings = Adjustments(strength=1.)

    def test_no_driver_until_opt_in_and_no_probe_on_status(self):
        self.assertIsNone(self.manager.handle({})['used'])
        self.manager.photo(self.frame, self.settings)
        self.probe.assert_not_called()
        status = self.manager.handle(dict(action='test'))
        self.assertTrue(status['active'])
        self.assertEqual(status['mode'], 'auto')
        self.assertFalse(status['used'])
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.probe.reset_mock()
        restart = GpuManager(self.path)
        self.assertEqual(restart.handle({})['mode'], 'auto')
        self.assertFalse(restart.handle({})['active'])
        self.assertEqual(restart.handle({})['gpu_ms'], 95.)
        restart.photo(self.frame, self.settings, 1999)
        restart.photo(self.frame, Adjustments(strength=0.))
        self.probe.assert_not_called()
        restart.photo(self.frame, self.settings, 2000, tiff=True)
        self.frame.photo.assert_called_with(self.settings, 2000, accelerator=self.engine, tiff=True)
        self.probe.assert_called_once()
        self.engine.benchmark.assert_called_once()
        self.assertTrue(restart.handle({})['used'])
        restart.photo(self.frame, self.settings, preview=True)
        self.frame.photo.assert_called_with(self.settings, 0, preview=True)
        self.assertTrue(restart.handle({})['used'])
        self.assertFalse(restart.handle(dict(action='cpu'))['active'])
        self.assertFalse(self.path.exists())
        restart.photo(self.frame, self.settings)
        self.frame.photo.assert_called_with(self.settings, 0)
        self.assertFalse(restart.handle({})['used'])

    def test_master_uses_native_size_for_acceleration(self):
        self.manager.handle(dict(action='test'))
        master = Adjustments(master_negative=True)
        self.manager.photo(self.frame, master, 640)
        self.frame.photo.assert_called_once_with(master, 640, accelerator=self.engine)
        self.manager.photo(self.frame, self.settings, 640)
        self.frame.photo.assert_called_with(self.settings, 640)
        self.assertFalse(self.manager.used)

    def test_retest_rejects_inaccurate_slow_and_invalid_results(self):
        self.manager.handle(dict(action='test'))
        for values in [(100, 96, 0), (100, 12, .00002), (100, 0, 0), (0, 17, 0),
                       (100, 43, -1.), (float('inf'), 22, 0), (100, 21, float('nan'))]:
            with self.subTest(values=values):
                self.engine.benchmark.return_value = values
                status = self.manager.handle(dict(action='test'))
                self.assertFalse(status['active'])
                self.assertEqual(status['mode'], 'cpu')
                self.assertFalse(self.path.exists())
                json.dumps(status, allow_nan=False)

    def test_changed_driver_clears_opt_in_and_requires_retest(self):
        self.manager.handle(dict(action='test'))
        self.engine.fingerprint = 'device/driver 2'
        restart = GpuManager(self.path)
        restart.photo(self.frame, self.settings)
        self.frame.photo.assert_called_once_with(self.settings, 0)
        self.assertFalse(self.path.exists())
        self.assertIn('driver changed', restart.handle({})['message'])

    def test_missing_runtime_or_device(self):
        self.probe.side_effect = ImportError('Missing OpenCL')
        state = self.manager.handle(dict(action='test'))
        self.assertFalse(state['active'])
        self.assertIn('OpenCL', state['message'])
        self.manager.photo(self.frame, self.settings)
        self.frame.photo.assert_called_once_with(self.settings, 0)

    def test_entire_frame_retried_only_once_and_cpu_errors_propagate(self):
        self.manager.handle(dict(action='test'))
        self.frame.photo.side_effect = [RuntimeError('GPU memory'), 'CPU result', OSError('CPU error')]
        self.assertEqual(self.manager.photo(self.frame, self.settings, tiff=True), 'CPU result')
        self.assertFalse(self.manager.handle({})['used'])
        self.assertFalse(self.manager.handle({})['active'])
        self.assertFalse(self.path.exists())
        with self.assertRaisesRegex(OSError, 'CPU error'):
            self.manager.photo(self.frame, self.settings, tiff=True)
        self.assertEqual(self.frame.photo.call_args_list, [
            call(self.settings, 0, tiff=True, accelerator=self.engine),
            call(self.settings, 0, tiff=True), call(self.settings, 0, tiff=True)])

    def test_malformed_preferences_and_unsupported_actions(self):
        self.path.parent.mkdir()
        for text in ['corrupt', '{}', 'null', '[]',
                     '{"fingerprint":"x","device":"d","cpu_ms":1,"gpu_ms":1,"max_error":0}']:
            self.path.write_text(text)
            self.assertEqual(GpuManager(self.path).handle({})['mode'], 'cpu')
        for data in [dict(action='force'), dict(action='test', device='x')]:
            with self.assertRaises(ValueError):
                self.manager.handle(data)
        self.probe.assert_not_called()

    def test_save_failure_leaves_verified_device_available_in_memory(self):
        with patch('gpu_manager.os.replace', side_effect=OSError('read-only')):
            status = self.manager.handle(dict(action='test'))
        self.assertTrue(status['active'])
        self.assertIn('Could not save', status['message'])
        self.assertFalse(any(self.path.parent.iterdir()))
