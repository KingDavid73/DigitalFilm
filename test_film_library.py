"""Film library persistence, interoperability and safe import regressions."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from app import Library
from film_library import CURATED, FilmLibrary, FORMAT, VERSION, validate_recipe


def recipe(name='First look', kind='stock', stock='portra400', **settings):
    return dict(format=FORMAT, version=VERSION, name=name, kind=kind, stock=stock, settings=settings)


class FilmLibraryTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.directory = self.folder / 'film-library'
        self.library = FilmLibrary(self.directory)

    def test_portable_recipes_and_user_storage(self):
        look = recipe('Dusk · 夏', kind='signature', grainEnabled=False, grain=1.2,
                      scatter_amount=35, calibration_curve=[0, 62, 128, 193, 255]*3, calibration_amount=80,
                      lab_lock=[.2, -.1, 0], lab_mode='locked', lab_ei=.5, lab_process=1,
                      exposure=.8, hsl=[[0, -15, 5]]*8, grade_hues=[20, 35, 45],
                      grade_amounts=[0, 22, 0], tone_curve=[[0, 0], [125, 116], [255, 255]])
        self.assertFalse(self.directory.exists())
        saved = self.library.handle(dict(op='save', recipe=look))['items'][0]
        reopened = FilmLibrary(self.directory).handle(dict(op='list'))['items']
        self.assertEqual(reopened, [saved])
        self.assertEqual(saved['recipe'], look)
        self.assertEqual(json.loads(next(self.directory.glob('*.json')).read_text()), look)
        ir = recipe('Infrared', stock='ir590aero', ir_filter='river', ir_separation=135, ir_gain=-.1)
        self.assertEqual(validate_recipe(ir), ir)
        with self.assertRaises(ValueError):
            validate_recipe(dict(ir, stock='portra400'))
        with self.assertRaises(ValueError):
            validate_recipe(dict(ir, settings={'ir_separation': 103}))

    def test_rename_replace_delete_and_stale_revision(self):
        entry = self.library.handle(dict(op='save', recipe=recipe()))['items'][0]
        with self.assertRaises(ValueError):
            self.library.handle(dict(op='save', recipe=recipe('first LOOK')))
        renamed = self.library.handle(dict(entry, op='rename', name='New'))['items'][0]
        self.assertEqual(renamed['recipe']['name'], 'New')
        with self.assertRaises(ValueError):
            self.library.handle(dict(entry, op='delete'))
        updated = self.library.handle(dict(renamed, op='update', recipe=recipe('New', grain=.8)))['items'][0]
        self.assertEqual(updated['recipe']['settings'], {'grain': .8})
        self.assertEqual(self.library.handle(dict(updated, op='delete'))['items'], [])

    def test_reject_invalid_imports(self):
        for settings in (dict(exposure=1), dict(brush=[]), dict(masks=[]), dict(crop=[0, 0, 1, 1]),
                         dict(id='x'), dict(raw='photo.raf'), dict(__proto__={}), dict(frame_number=3),
                         dict(grain=True), dict(grain=float('nan')), dict(emulsion='bad'), dict(paper={}),
                         dict(tone_curve=[[0, 0], [3, 5]]), dict(calibration_curve=[0, 1, 99, 49, 255]*3),
                         dict(lab_mode='locked'), dict(lab_lock=[None, 1, 1]), dict(scatter_radius=-5)):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.library.handle(dict(op='save', recipe=recipe(**settings)))
        for bad in (dict(recipe(), version=True), dict(recipe(), name='hello\nthere'),
                    dict(recipe(), stock='unknown'), dict(recipe(), filename='test'),
                    recipe(kind='signature', grade_hues=[45, 54, 360]),
                    recipe(kind='signature', hsl=[[0, 5, 0], [0, 0, 0]]),
                    recipe(kind='signature', contrast=float('inf'))):
            with self.assertRaises(ValueError):
                validate_recipe(bad)
        with self.assertRaises(ValueError):
            self.library.handle(dict(op='delete', id='../outside'))
        self.assertFalse(self.directory.exists())

    def test_failed_replacement_and_unreadable_entry(self):
        saved = self.library.handle(dict(op='save', recipe=recipe()))['items'][0]
        with patch('film_library.os.replace', side_effect=OSError('No space')), self.assertRaises(OSError):
            self.library.handle(dict(saved, op='rename', name='Renamed'))
        self.assertEqual(len(list(self.directory.iterdir())), 1)
        (self.directory / ('c'*32 + '.json')).write_bytes(b'{')
        index = self.library.handle(dict(op='list'))
        self.assertEqual(index['items'], [saved])
        self.assertEqual(index['invalid'], 1)

    def test_all_curated_modes_render(self):
        source = self.folder / 'photo.png'
        Image.fromarray(np.random.default_rng(27).integers(0, 255, (128, 192, 3), dtype='uint8')).save(source)
        lib = Library([source], self.folder, preference=self.folder/'prefs.json')
        state = lib.films.handle(dict(op='list'))
        self.assertEqual(state['curated'], CURATED)
        self.assertEqual(len(CURATED), 7)
        outputs = set()
        for look in CURATED:
            with self.subTest(name=look['name']):
                record = recipe(name=look['name'], stock=look['stock'], **look['settings'])
                validate_recipe(record)
                result = lib.process(dict(look['settings'], stock=look['stock'], id=lib.current,
                                          emulsion='auto', view='fast', trial=True), False)
                outputs.add(result[0])
        self.assertEqual(len(outputs), 7)
