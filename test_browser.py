"""Exercise folder selection, browsing and the editor handoff on loopback."""
from contextlib import contextmanager
from http.client import HTTPConnection
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from app import Library, server_context
from imaging import Frame, jpeg
from local_light import LocalLight
from portra import Adjustments
from straighten import crop_size, rotate


class BrowserTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.album = self.root / 'Fuji shoot'
        self.album.mkdir()
        self.path = self.album / 'Frame 2.PNG'
        pixels = np.random.default_rng(123).integers(256, size=(432, 640, 3), dtype='uint8')
        Image.fromarray(pixels).save(self.path)

    def test_directory_launch_is_lazy_and_naturally_ordered(self):
        raw = b'FUJIFILMCCD-RAW'.ljust(28, b' ') + b'X-E1'.ljust(20, b'\0')
        (self.album / 'frame 10.RAF').write_bytes(raw)
        (self.album / 'Frame 1.jpg').touch()
        (self.album / '.hidden.JPG').touch()
        (self.album / 'Frame 2.xmp').touch()
        (self.album / 'Subfolder').mkdir()
        (self.album / 'Subfolder' / 'Nested.tif').touch()
        with patch.object(Path, 'open', side_effect=AssertionError('Unexpected file read')):
            photos = Library([self.album], self.root / 'scratch')
            state = photos.state(initial=True)
        self.assertTrue(state['startBrowsing'])
        self.assertEqual(state['files'], [])
        self.assertIsNone(state['current'])
        self.assertIsNone(photos.frame)
        files = state['browser']['files']
        self.assertEqual([p['name'] for p in files], ['Frame 1.jpg', self.path.name, 'frame 10.RAF'])
        self.assertEqual([p['raw'] for p in files], [False, False, True])
        key = files[2]['id']
        photos.edit_browsed(key)
        self.assertTrue(photos.state()['files'][0]['irDefault'])
        self.assertEqual(photos.open_folder(self.album)['files'][2]['id'], key)
        self.assertEqual(list(photos.items), [key])

    @contextmanager
    def session(self, *folders):
        picker = Mock(side_effect=folders)
        with patch('app.sample_folders', return_value=()), server_context(
                [], folder_chooser=picker, preference=self.root / 'prefs' / 'folder.json') as server:
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .02}, daemon=True)
            thread.start()
            self.server = server
            try:
                yield server.photos
            finally:
                server.shutdown()
                thread.join()

    def post(self, route, data=None, status=200, origin=None):
        server = self.server
        conn = HTTPConnection('127.0.0.1', server.server_port, timeout=10)
        try:
            conn.request('POST', server.prefix + route, json.dumps(data or {}),
                         {'Content-Type': 'application/json', 'Origin': origin or server.origin})
            response = conn.getresponse()
            body = response.read()
            self.assertEqual(response.status, status, route)
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            if response.getheader('Content-Type') == 'image/jpeg':
                return body, response.headers
            return json.loads(body)
        finally:
            conn.close()

    def test_export_folder_survives_restart_and_drops(self):
        self.enterContext(patch('app.print', create=True))
        dest = self.root / 'OneDrive' / 'Prints – 東京'
        dest.mkdir(parents=True)
        with self.session() as photos:
            self.server.export_chooser = Mock(side_effect=[dest, None])
            selected = self.post('export-folder', {'path': str(self.root)})
            self.assertEqual(selected['folder'], str(dest))
            self.assertEqual(self.post('export-folder'), selected)
            key = photos.add([self.path])
            first = Path(self.post('export', dict(id=key, format='jpeg'))['path'])
            self.assertEqual(first.parent, dest)
            original = first.read_bytes()
        with self.session() as photos:
            self.assertEqual(photos.state()['destination'], selected)
            dropped = photos.scratch / self.path.name
            dropped.write_bytes(self.path.read_bytes())
            key = photos.add([dropped])
            again = Path(self.post('export', dict(id=key, format='jpeg'))['path'])
            self.assertEqual(again.parent, dest)
            self.assertNotEqual(first, again)
            self.assertEqual(first.read_bytes(), original)
            self.assertEqual(Path(self.post('export', dict(id=key))['path']).parent, dest)
            self.post('export-folder', {'default': True})
        with self.session() as photos:
            key = photos.add([self.path])
            self.assertEqual(Path(self.post('export', dict(id=key))['path']).parent,
                             self.album / 'Developed')

    def test_source_and_export_chooser_locations_are_independent(self):
        dest = self.root / 'OneDrive' / 'Exports'
        dest.mkdir(parents=True)
        second = self.root / 'Next shoot'
        second.mkdir()
        another = second / 'Frame.jpg'
        another.write_bytes(self.path.read_bytes())
        with self.session(self.album, None, second) as photos:
            self.server.export_chooser = Mock(side_effect=[dest, None])
            self.post('browse-folder')
            self.server.folder_chooser.assert_called_with(initial=None)
            key = self.post('browse-folder')  # Cancel preserves the starting location.
            self.assertIsNone(key)
            self.server.folder_chooser.assert_called_with(initial=self.album)
            self.post('browse-edit', {'id': photos.browser()['files'][0]['id']})
            self.post('export-folder')
            self.server.export_chooser.assert_called_with(initial=None)
            self.assertEqual(Path(self.post('export', dict(id=photos.current, format='jpeg'))['path']).parent, dest)
            self.post('browse-folder')
            self.server.folder_chooser.assert_called_with(initial=self.album)
            self.post('export-folder')
            self.server.export_chooser.assert_called_with(initial=dest)
        with self.session(None, None) as photos:
            self.server.export_chooser = Mock(return_value=None)
            self.post('browse-folder')
            self.server.folder_chooser.assert_called_with(initial=second)
            self.server.chooser = Mock(return_value=[self.path])
            self.post('open')
            self.server.chooser.assert_called_with(initial=second)
            self.post('browse-folder')
            self.server.folder_chooser.assert_called_with(initial=self.album)
            self.post('export-folder')
            self.server.export_chooser.assert_called_with(initial=dest)
            self.post('export-folder', {'default': True})
        with self.session(None) as photos:
            self.server.export_chooser = Mock(return_value=None)
            self.post('browse-folder')
            self.server.folder_chooser.assert_called_with(initial=self.album)
            self.post('export-folder')
            self.server.export_chooser.assert_called_with(initial=None)

    def test_missing_or_unwritable_export_folder(self):
        dest = self.root / 'OneDrive'
        dest.mkdir()
        with self.session() as photos:
            self.server.export_chooser = Mock(return_value=dest)
            selected = self.post('export-folder')
            data = dict(id=photos.add([self.path]), format='jpeg')
            dest.rmdir()
            self.assertTrue(self.post('export', data, status=400)['destinationError'])
            self.assertFalse(dest.exists())
            dest.mkdir()
            with patch('app.tempfile.NamedTemporaryFile', side_effect=PermissionError('read only')):
                self.assertTrue(self.post('export', data, status=400)['destinationError'])
            self.assertFalse((self.album / 'Developed').exists())
            self.assertEqual(photos.state()['destination'], selected)
            self.assertEqual(Path(self.post('export', data)['path']).parent, dest)

    def test_cancel_empty_selection_and_stale_ids(self):
        second = self.root / 'Another folder'
        second.mkdir()
        with self.session(self.album, None, second, second) as photos, patch('app.print', create=True):
            listing = self.post('browse-folder', {'path': str(second)})
            self.assertEqual(listing['name'], self.album.name)
            key = listing['files'][0]['id']
            self.assertIsNone(self.post('browse-folder'))
            self.assertEqual(photos.browser(), listing)
            self.assertIn('error', self.post('browse-folder', status=400))
            self.assertEqual(photos.browser(), listing)
            (second / 'other.jpg').touch()
            self.post('browse-folder')
            for route in ('browse-image', 'browse-inspect', 'browse-edit'):
                for invalid in (key, str(self.path), '../' + self.path.name, []):
                    self.assertIn('error', self.post(route, {'id': invalid}, status=400))
            self.post('browse-folder', status=403, origin='https://example.invalid')
            self.assertEqual(photos.items, {})
            self.assertIsNone(photos.frame)

    def test_browse_add_registers_targets_without_changing_the_reference(self):
        raw = b'FUJIFILMCCD-RAW'.ljust(28, b' ') + b'X-E1'.ljust(20, b'\0')
        (self.album / 'Frame 3.RAF').write_bytes(raw)
        stale = self.album / 'Frame 4.jpg'
        stale.touch()
        with self.session(self.album) as photos:
            source, infrared, missing = [f['id'] for f in self.post('browse-folder')['files']]
            self.post('browse-edit', dict(id=source))
            self.post('preview', dict(id=source, edge=320))
            frame = photos.frame
            stale.unlink()
            ids = [infrared, missing, infrared, source, missing, str(self.path)]
            with patch.object(Frame, 'open', side_effect=AssertionError('Unexpected decode')):
                result = self.post('browse-add', dict(ids=ids))
                self.assertEqual(self.post('browse-add', dict(ids=ids)), result)
            self.assertEqual(result['files'], [
                dict(id=infrared, name='Frame 3.RAF', raw=True, irDefault=True),
                dict(id=source, name=self.path.name, raw=False, irDefault=False)])
            self.assertEqual(result['skipped'], [missing, str(self.path)])
            self.assertEqual(list(photos.items), [source, infrared])
            self.assertEqual(photos.current, source)
            self.assertIs(photos.frame, frame)
            self.assertEqual(self.post('select', dict(id=infrared))['current'], infrared)

    def test_browse_add_validates_the_entire_batch_before_registration(self):
        with self.session(self.album) as photos, patch('app.print', create=True):
            key = self.post('browse-folder')['files'][0]['id']
            for invalid in (None, key, [], [key, {}], [key] * 201):
                self.assertIn('error', self.post('browse-add', dict(ids=invalid), status=400))
            self.assertEqual(photos.items, {})
            result = self.post('browse-add', dict(ids=[key] * 200))
            self.assertEqual([f['id'] for f in result['files']], [key])
            self.assertEqual(result['skipped'], [])
            self.assertIsNone(photos.current)

    def test_preview_inspect_edit_and_export(self):
        before = self.path.read_bytes()
        with self.session(self.album) as photos:
            key = self.post('browse-folder')['files'][0]['id']
            for thumb, size in ((True, (208, 140)), (False, (640, 432))):
                data, headers = self.post('browse-image', dict(id=key, thumb=thumb))
                self.assertEqual(headers['X-Source'], 'Original')
                self.assertEqual(Image.open(io.BytesIO(data)).size, size)
            self.assertIsNone(photos.frame)
            native = dict(id=key, native=True, width=180, height=112, x=.985, y=.25)
            data, headers = self.post('browse-inspect', native)
            self.assertEqual(headers['X-Size'], '640 x 432')
            full = Frame.open(self.path).photo(Adjustments(strength=0, grain=0), before=True)
            reference = io.BytesIO()
            jpeg(full[52:164, 460:], reference, 98)
            self.assertEqual(data, reference.getvalue())
            fitted, _ = self.post('browse-inspect', dict(id=key, width=480, height=216))
            self.assertEqual(Image.open(io.BytesIO(fitted)).size, (320, 216))
            self.assertEqual(photos.items, {})
            self.assertEqual(list(self.album.iterdir()), [self.path])
            self.assertEqual(list(photos.scratch.iterdir()), [])
            state = self.post('browse-edit', dict(id=key))
            self.assertEqual(state['current'], key)
            self.assertEqual([p['id'] for p in state['files']], [key])
            self.post('preview', dict(id=key, exposure=1, edge=320))
            self.assertEqual(self.post('browse-inspect', native)[0], data)
            saved = self.post('export', dict(id=key, format='jpeg'))
            path = Path(saved['path'])
            self.assertEqual(path.parent, self.album / 'Developed')
            with Image.open(path) as result:
                self.assertEqual((result.format, result.size), ('JPEG', (640, 432)))
                result.load()
        self.assertEqual(self.path.read_bytes(), before)

    def test_geometry_lighting_and_sharing_pipeline(self):
        photos = Library([self.path], self.root / 'scratch')
        options = dict(id=photos.current, base='clean', format='jpeg', preset='square',
                       angle=.7, vignette=1, subject_enabled=True, subject_x=.35,
                       subject_ev=.3, background_ev=-.4, feather=70)
        body, headers = photos.process(options, False)
        width, height = crop_size(640, 432, .7)
        self.assertEqual(headers['X-Output'], '1080 x 1080')
        self.assertEqual(headers['X-Content'], f'{width} x {height}')
        self.assertEqual(Image.open(io.BytesIO(body)).size, (1080, 1080))
        saved = photos.process(options, True)
        self.assertIn('Clean-square', saved['path'])
        with Image.open(saved['path']) as jpg:
            self.assertEqual(jpg.size, (1080, 1080))
            self.assertTrue(jpg.info.get('icc_profile'))
            self.assertEqual(jpg.getpixel((0, 0)), (32, 32, 32))

        # Always start from the sensor, including after a previous rotation.
        import tifffile
        original = Frame.open(self.path)
        options.update(angle=-1.51, preset='', format='tiff')
        dest = photos.process(options, True)
        original.pixels = rotate(original.pixels, options['angle'])
        expected = original.photo(Adjustments(strength=0, grain=0), tiff=True,
                                  lighting=LocalLight.from_data(options))
        np.testing.assert_array_equal(tifffile.imread(dest['path']), expected)
        _, reset = photos.process(dict(id=photos.current, base='clean'), False)
        self.assertEqual(reset['X-Output'], '640 x 432')
        for invalid in [dict(angle=15.1), dict(angle=float('nan')), dict(base='invalid'),
                        dict(base='camera'), dict(preset='../bad'), dict(format='tiff'),
                        dict(radius_x=0), dict(feather=120), dict(vignette=-3)]:
            with self.assertRaises(ValueError):
                photos.process({**options, 'format':'jpeg', 'preset':'story', **invalid}, False)


if __name__ == '__main__':
    unittest.main()
