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
                                   studio=dict(style='low-key', side='right', amount=125, background=-1.3,
                                               key_angle=137, rim_angle=-51, key_softness=19, rim_softness=82,
                                               key_temperature=3800, key_gel_hue=40, key_gel_strength=17,
                                               rim_temperature=8200, rim_gel_hue=220, rim_gel_strength=58),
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
        # Source navigation remembers the launch folder, but browsing and
        # virtual copies must not create a saved session or signing key.
        self.assertEqual({p.name for p in self.folder.parent.iterdir()}, {'source-folder.json'})
        self.assertFalse(self.folder.exists())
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

    def test_scanners_follow_photos_while_master_negative_follows_output(self):
        payload = self.recipe()
        first, second, legacy = payload['edits'].values()
        first.update(scanner='noritsu', scanner_amount=88, scanner_on=False)
        second.update(scanner='frontier', scanner_amount=61, scanner_on=True)
        payload['output']['master_negative'] = True
        brief = self.intent()
        brief['pinned'][0]['settings'] = dict(scanner='drum', scanner_amount=45)
        payload.update(rememberIntent=True, intents={self.lib.current: brief})
        saved = self.handle('session-save', payload)
        reopened = self.handle('session-open', saved)
        self.assertEqual(list(reopened['edits'].values()), [first, second, legacy])
        self.assertIs(reopened['output']['master_negative'], True)
        self.assertEqual(reopened['intents'][reopened['current']], brief)

    def test_reject_invalid_scanner_and_export_controls(self):
        for fields in (dict(scanner='unknown'), dict(scanner=['original']), dict(scanner_amount=True),
                       dict(scanner_amount=-1), dict(scanner_amount=101), dict(scanner_amount=12.5),
                       dict(scanner_on='off')):
            payload = self.recipe()
            payload['edits'][self.lib.current].update(fields)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.handle('session-save', payload)
        for invalid in (1, None, 'false'):
            payload = self.recipe()
            payload['output']['master_negative'] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.handle('session-save', payload)
        self.assertFalse(self.folder.exists())

    def test_print_recipes_restore_with_independent_scanner_and_legacy_edits(self):
        payload = self.recipe()
        first, second, legacy = payload['edits'].values()
        first.update(paper='crystal', paper_amount=86, paper_on=False,
                     paper_yellow=-22, paper_magenta=10, paper_ev=.3, scanner='drum')
        second.update(paper='fiber', paper_enlargement=1, paper_contrast=38, paper_on=True)
        brief = self.intent()
        brief['pinned'][0]['settings'] = dict(
            paper='endura', paper_ev=-.4, paper_magenta=-5, paper_yellow=2,
            paper_enlargement=16, paper_contrast=-12, paper_amount=65, scanner='frontier')
        payload.update(rememberIntent=True, intents={self.lib.current: brief})
        saved = self.handle('session-save', payload)
        result = self.handle('session-open', saved)
        self.assertEqual(list(result['edits'].values()), [first, second, legacy])
        self.assertEqual(result['intents'][result['current']], brief)

    def test_invalid_print_controls_never_reach_session_or_pinned_recipe(self):
        for fields in (dict(paper='unknown'), dict(paper=['pearl']), dict(paper_on='yes'),
                       dict(paper_amount=101), dict(paper_ev=2.1), dict(paper_yellow=True),
                       dict(paper_magenta=-51), dict(paper_contrast=12.5),
                       dict(paper_enlargement=0), dict(paper_enlargement=17)):
            payload = self.recipe()
            payload['edits'][self.lib.current].update(fields)
            with self.subTest(edit=fields), self.assertRaises(ValueError):
                self.handle('session-save', payload)
            brief = self.intent()
            brief['pinned'][0]['settings'] = fields
            with self.subTest(pin=fields), self.assertRaises(ValueError):
                self.handle('session-save', self.recipe() | dict(
                    rememberIntent=True, intents={self.lib.current: brief}))
        self.assertFalse(self.folder.exists())

    def test_film_color_preserves_bypassed_settings_legacy_daylight_and_pin(self):
        payload = self.recipe()
        first, second, legacy = payload['edits'].values()
        first.update(chemistry=200, spectral_light='led', spectral_amount=76, response_on=False)
        second.update(chemistry=53, spectral_light='shade', spectral_amount=100,
                      response_on=True, spectral=True, interlayer=True)
        legacy.update(spectral=True, interlayer=False)
        brief = self.intent()
        brief['pinned'][0]['settings'].update(
            chemistry=100, spectral_light='fluorescent', spectral_amount=44)
        payload.update(rememberIntent=True, intents={self.lib.current: brief})
        saved = self.handle('session-save', payload)
        restarted = Library([self.paths[1]], self.scratch, preference=self.preference)
        result = restarted.sessions.handle('session-open', saved)
        self.assertEqual(list(result['edits'].values()), [first, second, legacy])
        self.assertEqual(result['intents'][result['current']], brief)

    def test_invalid_film_color_rejected_in_edits_and_pinned_drafts(self):
        for fields in (dict(chemistry=-1), dict(chemistry=201), dict(chemistry=True),
                       dict(chemistry=50.5), dict(spectral_light='sun'), dict(spectral_light=['led']),
                       dict(spectral_amount=-1), dict(spectral_amount=101), dict(spectral_amount=4.5),
                       dict(spectral_amount=False), dict(response_on='off')):
            payload = self.recipe()
            payload['edits'][self.lib.current].update(fields)
            with self.subTest(edit=fields), self.assertRaises(ValueError):
                self.handle('session-save', payload)
            brief = self.intent()
            brief['pinned'][0]['settings'] = fields
            with self.subTest(pin=fields), self.assertRaises(ValueError):
                self.handle('session-save', self.recipe() | dict(
                    rememberIntent=True, intents={self.lib.current: brief}))
        self.assertFalse(self.folder.exists())

    def test_emulsion_structure_preserves_disabled_sliders_legacy_edits_and_pins(self):
        payload = self.recipe()
        first, second, legacy = payload['edits'].values()
        first.update(grain_size=200, grain_clump=85, grain_tone=-40, dye_spread=45,
                     film_detail=-20, structure_on=False, scan_size=60)
        second.update(grain_size=50, grain_clump=10, grain_tone=40, dye_spread=15,
                      film_detail=75, structure_on=True, grainEnabled=False)
        legacy.update(emulsion='classic', grain=.6, scan_enabled=True, scan_size=150)
        brief = self.intent()
        brief['pinned'][0]['settings'].update(grain_size=130, grain_clump=50, grain_tone=-25,
                                              dye_spread=35, film_detail=-20)
        payload.update(rememberIntent=True, intents={self.lib.current: brief})
        saved = self.handle('session-save', payload)
        restarted = Library([self.paths[1]], self.scratch, preference=self.preference)
        result = restarted.sessions.handle('session-open', saved)
        self.assertEqual(list(result['edits'].values()), [first, second, legacy])
        self.assertEqual(result['intents'][result['current']], brief)

    def test_invalid_structure_rejected_even_when_disabled_or_pinned(self):
        for fields in (dict(grain_size=49), dict(grain_size=201), dict(grain_size=100.5),
                       dict(grain_clump=101), dict(grain_clump=False), dict(grain_tone=-101),
                       dict(grain_tone=101), dict(dye_spread=-1), dict(dye_spread=101),
                       dict(film_detail=101), dict(film_detail=-101), dict(structure_on='no')):
            payload = self.recipe()
            payload['edits'][self.lib.current].update(dict(structure_on=False) | fields)
            with self.subTest(edit=fields), self.assertRaises(ValueError):
                self.handle('session-save', payload)
            brief = self.intent()
            brief['pinned'][0]['settings'] = fields
            with self.subTest(pin=fields), self.assertRaises(ValueError):
                self.handle('session-save', self.recipe() | dict(
                    rememberIntent=True, intents={self.lib.current: brief}))
        self.assertFalse(self.folder.exists())

    def test_film_density_restores_per_photo_bypass_and_pinned_draft(self):
        payload = self.recipe()
        first, second, legacy = payload['edits'].values()
        first.update(film_toe=-100, film_midtones=35, film_shoulder=100, density_color=70,
                     density_detail=-35, density_on=False, print_toe=40, print_shoulder=-30)
        second.update(film_toe=100, film_midtones=-65, film_shoulder=-100, density_color=-100,
                      density_detail=100, density_on=True, microcontrast=10, film_detail=15)
        legacy.update(print_toe=25, print_contrast=50, print_shoulder=20, microcontrast=30)
        brief = self.intent()
        brief['pinned'][0]['settings'].update(film_toe=20, film_midtones=45, film_shoulder=40,
                                              density_color=55, density_detail=60)
        payload.update(rememberIntent=True, intents={self.lib.current: brief})
        saved = self.handle('session-save', payload)
        restarted = Library([self.paths[1]], self.scratch, preference=self.preference)
        result = restarted.sessions.handle('session-open', saved)
        self.assertEqual(list(result['edits'].values()), [first, second, legacy])
        self.assertEqual(result['intents'][result['current']], brief)

    def test_invalid_density_rejected_even_when_disabled_or_pinned(self):
        for fields in (dict(film_toe=-101), dict(film_midtones=101), dict(film_shoulder=True),
                       dict(density_color=12.5), dict(density_detail='45'), dict(density_on=1)):
            payload = self.recipe()
            payload['edits'][self.lib.current].update(dict(density_on=False) | fields)
            with self.subTest(edit=fields), self.assertRaises(ValueError):
                self.handle('session-save', payload)
            brief = self.intent()
            brief['pinned'][0]['settings'] = fields
            with self.subTest(pin=fields), self.assertRaises(ValueError):
                self.handle('session-save', self.recipe() | dict(
                    rememberIntent=True, intents={self.lib.current: brief}))
        self.assertFalse(self.folder.exists())

    @staticmethod
    def intent():
        pin = dict(title='Quiet field', rationale='Draw attention to the fuselage.',
                   settings=dict(stock='portra400', temperature=None, grain=.65,
                                 film_border='120', border_labels=True, frame_number=4, leak_style='ruby',
                                 leak_width=36, leak_amount=40, leak_side='top', leak_seed=218,
                                 roll_side='left', roll_cut=12, roll_finish='blank',
                                 contrast=10, studio=dict(key_angle=60, rim_angle=-90, key_softness=5, rim_softness=100,
                                                         key_temperature=3200, key_gel_hue=0, key_gel_strength=25,
                                                         rim_temperature=12000, rim_gel_hue=200, rim_gel_strength=100),
                                 add_masks=[dict(type='radial', x=.4, y=.5)],
                                 add_brush=[dict(name='Light', ev=.25,
                                                 strokes=[dict(points=[[.3, .55], [.44, .5]])])]))
        return dict(intent='Follow the light', protect='White paint',
                    feedback='Keep it subtle', pinned=[pin])

    def test_briefs_require_opt_in_and_can_be_removed(self):
        payload = self.recipe() | dict(intents={self.lib.current: self.intent()})
        saved = self.handle('session-save', payload)
        path = self.folder / (saved['id'] + '.json')
        # A v1 file without the optional extension stays readable.
        self.assertNotIn('rememberIntent', json.loads(path.read_text()))
        self.assertNotIn('Follow the light', path.read_text())
        saved = self.handle('session-save', payload | saved | {'rememberIntent': True})
        self.assertTrue(saved['rememberIntent'])
        self.assertIn('Follow the light', path.read_text())
        self.assertNotIn('Follow the light', json.dumps(self.handle('session-list', {})))
        saved = self.handle('session-save', payload | saved | {'rememberIntent': False})
        self.assertNotIn('Follow the light', path.read_text())
        self.assertFalse(saved['rememberIntent'])
        self.assertEqual(self.handle('session-open', saved)['intents'], {})

    def test_intents_follow_independent_variants_across_remaps_and_save_as(self):
        first, original, last = self.lib.items
        self.lib.current = original
        copy = self.handle('virtual-copy', dict(id=original))['current']
        original_note, copy_note = self.intent() | dict(regions=[dict(x=.1,y=.2,w=.3,h=.2,note='Lift this face')]), dict(intent='Bolder light', pinned=[])
        saved = self.handle('session-save', self.recipe() | dict(
            rememberIntent=True, intents={original:original_note, copy:copy_note, last:dict(intent='Third')}))
        reopened = self.handle('session-open', saved)
        current_ids = list(self.lib.items)
        self.assertEqual(reopened['current'], current_ids[2])
        self.assertEqual(reopened['intents'][current_ids[1]], original_note)
        self.assertEqual(reopened['intents'][current_ids[2]], copy_note)
        second = self.handle('session-save', self.recipe() | dict(
            name='Another version', rememberIntent=True, intents=reopened['intents']))
        doc = json.loads((self.folder / (second['id'] + '.json')).read_text())
        self.assertEqual([i['id'] for i in doc['photos']], [first, original, copy, last])
        self.assertEqual(doc['current'], copy)
        self.paths[-1].unlink()
        partial = self.handle('session-open', second)
        self.assertEqual(partial['missing'], ['Frame 3.jpg'])
        self.assertEqual(list(partial['intents'].values()), [original_note, copy_note])
        self.assertEqual(partial['group'], list(reversed(self.lib.items)))
        self.assertEqual(partial['picks'], [])
        self.assertFalse(set(current_ids).intersection(partial['intents']))

    def test_reject_invalid_pins_or_unrelated_data(self):
        payload = self.recipe() | dict(rememberIntent=True)
        base = self.intent()
        pin = base['pinned'][0]
        bad = [dict(history=['secret']), dict(references=['path']), dict(intent='x'*1501),
               dict(feedback=42), dict(regions=[dict(x=.8,y=0,w=.4,h=.3,note='Out of frame')]),
               dict(regions=[dict(x=.1,y=0,w=.3,h=.3,note=42)]),
               dict(regions=[dict(x=.1,y=0,w=.3,h=.3,note='x'*321)]),
               dict(regions=[dict(x=.1,y=0,w=.3,h=.3,note='Fine')]*13),
               dict(pinned=[pin, pin]), dict(pinned=[pin | dict(jpeg='image')])]
        for values in (dict(path='/a.jpg'), dict(contrast='password'), dict(stock='fake'),
                       dict(scanner='unknown'), dict(scanner_amount=101), dict(scanner_amount=False),
                       dict(master_negative=True), dict(scanner_on=False), dict(paper_on=False),
                       dict(density_on=False),
                       dict(studio=dict(jwt='no')), dict(studio=dict(key_temperature=1900)),
                       dict(studio=dict(rim_gel_hue=361)), dict(studio=dict(key_gel_strength=101)),
                       dict(add_masks=[dict(type='radial', path='file')]),
                       dict(add_brush=[dict(ref='private')]), dict(auto={'client_id':'no'})):
            bad.append(dict(pinned=[pin | dict(settings=values)]))
        for case in bad:
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.handle('session-save', payload | dict(intents={self.lib.current: base | case}))
        with self.assertRaises(ValueError):
            self.handle('session-save', payload | dict(intents={'unopened': base}))
        self.assertFalse(self.folder.exists())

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
