"""Test session safety, path provenance and independent virtual copies."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import Library


class SessionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.preference = self.root / 'prefs' / 'export-folder.json'
        self.folder = self.preference.with_name('sessions')
        self.scratch = self.root / 'uploads'
        self.paths = [self.root / name for name in ('Frame 1.raf', 'Frame 2.jpg', 'Frame 3.jpg')]
        self.paths[0].write_bytes(b'FUJIFILMCCD-RAW'.ljust(28, b' ') + b'X-E1\0')
        for path in self.paths[1:]:
            path.write_bytes(b'photo')
        self.lib = Library(self.paths, self.scratch, preference=self.preference)
        self.handle = self.lib.sessions.handle

    def recipe(self):
        ids = list(self.lib.items)
        return dict(current=self.lib.current, name='Rose garden',
                    edits={k: dict(exposure=i/4, masks=[dict(type='radial', angle=i)],
                                   brush=[dict(name='Lift', ev=.25, range='shadows',
                                               strokes=[dict(r=.2, points=[[.4, .5], [.6, .5]])])],
                                   studio=dict(style='low-key', side='right', amount=125, background=-1.3),
                                   repairs=[dict(kind='dust', x=.25, y=.5, r=.01)]) for i, k in enumerate(ids)},
                    output=dict(format='jpeg', quality=87, edge='2048', intent='glossy', long_inches=26),
                    picks=[ids[-1], 'unopened'], group=ids[::-1])

    def test_open_after_restart_reuses_source_and_remaps_recipe_ids(self):
        original = self.lib.current
        state = self.handle('virtual-copy', {'id': original})
        self.assertEqual(state['files'][1]['copy'], 1)
        self.assertTrue(state['files'][1]['irDefault'])
        self.assertEqual(state['current'], state['files'][1]['id'])
        self.assertEqual(self.lib.items[state['current']], self.paths[0])
        self.assertEqual(self.handle('session-list', {})['sessions'], [])
        self.assertFalse(self.folder.parent.exists())
        payload = self.recipe()
        saved = self.handle('session-save', payload)
        reopened = Library([self.paths[1]], self.scratch, preference=self.preference)
        self.assertEqual([saved], reopened.sessions.handle('session-list', {})['sessions'])
        result = reopened.sessions.handle('session-open', saved)
        ids = list(reopened.items)
        self.assertFalse(set(ids) & set(self.lib.items))
        self.assertEqual(result['current'], ids[1])
        self.assertEqual(result['picks'], [ids[-1]])
        self.assertEqual(result['group'], ids[::-1])
        self.assertEqual(result['output'], payload['output'])
        self.assertEqual(list(result['edits'].values()), list(payload['edits'].values()))
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertIsNone(reopened.frame)
        self.assertEqual(reopened.open_folder(self.root)['files'][0]['id'], ids[0])

    def test_copy_number_and_removal_never_delete_original(self):
        original = self.lib.current
        with self.assertRaisesRegex(ValueError, 'Only virtual'):
            self.handle('virtual-delete', {'id':original})
        first = self.handle('virtual-copy', {'id':original})['current']
        second = self.handle('virtual-copy', {'id':first})['current']
        self.assertEqual(self.lib.describe(second)['copy'], 2)
        self.assertEqual(self.handle('virtual-delete', {'id':second})['current'], first)
        self.assertEqual(self.handle('virtual-delete', {'id':first})['current'], original)
        self.assertEqual(list(self.lib.items.values()), self.paths)
        self.assertEqual(self.lib.sessions.copies, {})
        self.assertTrue(self.paths[0].is_file())

    def test_missing_changed_and_total_failure(self):
        saved = self.handle('session-save', self.recipe())
        self.paths[0].unlink()
        self.paths[1].write_bytes(b'new photo')
        result = self.handle('session-open', saved)
        self.assertEqual(result['missing'], [self.paths[0].name])
        self.assertEqual(result['changed'], [self.paths[1].name])
        self.assertEqual(list(self.lib.items.values()), self.paths[-1:])
        self.assertEqual(self.lib.items[self.lib.current], self.paths[-1])
        self.paths[2].unlink()
        with self.assertRaisesRegex(ValueError, 'All photos'):
            self.handle('session-open', saved)
        self.assertEqual(self.lib.current, result['current'])

    def test_never_follow_client_or_altered_session_paths(self):
        data = self.recipe()
        data['name'] = '../../../untrusted'
        data['path'] = str(self.root / 'evil.jpg')
        saved = self.handle('session-save', data)
        file = self.folder / (saved['id'] + '.json')
        body = json.loads(file.read_text())
        self.assertEqual(body['photos'][0]['path'], str(self.paths[0]))
        body['photos'][0]['path'] = str(self.root / 'other.jpg')
        file.write_text(json.dumps(body))
        with patch('sessions._stamp', side_effect=AssertionError('Unexpected access')):
            with self.assertRaisesRegex(ValueError, 'unavailable'):
                self.handle('session-open', saved)
            self.assertEqual(self.handle('session-list', {}), dict(sessions=[], skipped=1))
            for action in ('session-open', 'session-save'):
                with self.assertRaisesRegex(ValueError, 'Select a saved session'):
                    self.handle(action, data | {'id':'../../foreign'})

    def test_atomic_replace_conflict_and_duplicate_names(self):
        payload = self.recipe()
        one = self.handle('session-save', payload)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.handle('session-save', payload | {'name':' rose garden '})
        with patch('sessions.os.replace', side_effect=PermissionError()):
            with self.assertRaises(PermissionError):
                self.handle('session-save', payload | one)
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        self.assertEqual(self.handle('session-list', {})['sessions'], [one])
        two = self.handle('session-save', payload | one)
        self.assertNotEqual(one['revision'], two['revision'])
        with self.assertRaisesRegex(ValueError, 'updated elsewhere'):
            self.handle('session-save', payload | one)

    def test_reject_dropped_photos_and_bad_recipes(self):
        data = self.recipe()
        data['edits'][self.lib.current]['repairs'] = [dict(kind='dust', r=0)]
        with self.assertRaises(ValueError):
            self.handle('session-save', data)
        self.scratch.mkdir()
        path = self.scratch / 'upload.jpg'
        path.touch()
        self.lib.add([path])
        with self.assertRaisesRegex(ValueError, 'temporary'):
            self.handle('session-save', self.recipe())
        self.assertFalse(self.folder.exists())
