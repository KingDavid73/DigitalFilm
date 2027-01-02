"""Portable film recipes. The editor applies independent copies to each photo."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
from tempfile import NamedTemporaryFile

from emulsion import STRUCTURE
from film_calibration import calibration_settings
from film_density import DENSITY_FIELDS
from film_lab import lab_settings
from film_response import LIGHTS
from optical_print import PAPERS
from print_curve import parse_points
from stocks import STOCKS
from virtual_scanner import SCANNERS


# Sparse overrides of the stock defaults. The underlying film stays editable.
CURATED = [
    dict(name='Clean scan', stock='portra400',
         description='Fine grain and a neutral scan with gentle highlight compression.',
         settings=dict(scanner='neutral', scanner_amount=82, grain=.55, grain_size=82,
                       film_shoulder=18, film_detail=10)),
    dict(name='Frontier lab', stock='pro400h',
         description='Deep blacks with a cool daylight palette. The lab balances each frame before scanning.',
         settings=dict(scanner='frontier', lab_mode='auto', lab_compensation=62, lab_balance=42,
                       spectral_light='daylight', spectral_amount=55, chemistry=65, film_midtones=14,
                       density_color=26, grain_size=92, grain_clump=15)),
    dict(name='Editorial film', stock='portra400',
         description='Open shadows, smooth highlights and pronounced middle tones with a restrained Noritsu scan.',
         settings=dict(scanner='noritsu', scanner_amount=65, film_toe=22, film_midtones=32,
                       film_shoulder=44, calibration_stock=65, density_color=18, density_detail=30, grain=.8,
                       grain_clump=24, scatter_amount=42, chemistry=60, interlayer=True)),
    dict(name='Consumer film', stock='gold200',
         description='Warm colors and a punchier minilab scan with uneven 35 mm grain.',
         settings=dict(scanner='minilab', film_scale='35mm', grain_size=135, grain_clump=52,
                       grain_tone=-15, film_midtones=34, density_color=36, scatter_amount=76,
                       chemistry=45, calibration_stock=65, lab_mode='auto', lab_compensation=45, lab_balance=20)),
    dict(name='Optical print', stock='ektar100',
         description='An optical enlargement on color paper with gentle spread and crisp detail.',
         settings=dict(paper='endura', paper_amount=100, paper_contrast=8, paper_enlargement=7,
                       calibration_stock=65, dye_spread=16, film_detail=12, film_shoulder=20, grain_size=85, interlayer=True)),
    dict(name='Cinema negative', stock='cinestill800t',
         description='Tungsten color, glowing practical lights and softer edges around bright signs.',
         settings=dict(film_scale='35mm', spectral_light='tungsten', spectral_amount=65, chemistry=55,
                       scatter_amount=115, scatter_radius=125, scatter_color=78, scatter_backing=32,
                       scatter_threshold=1, film_shoulder=40, film_detail=-12, grain_clump=34,
                       lab_process=1, lab_ei=-.7, scanner='drum', scanner_amount=52)),
    dict(name='Vintage darkroom', stock='trix400',
         description='A yellow filter, clustered grain and a warm fiber print with deep blacks.',
         settings=dict(mono_filter='yellow', filter_strength=82, paper='fiber', paper_contrast=18,
                       print_tone='warm', tone_amount=36, grain_size=145, grain_clump=56,
                       grain_tone=-15, dye_spread=18, film_scale='35mm', film_midtones=26)),
]

FORMAT = 'digital-film-look'
VERSION = 1
_LIMIT = 32 * 1024
_ID = re.compile('[0-9a-f]{32}')
_SIGNED = (-100, 100)
_PERCENT = (0, 100)
# The editor uses the same whitelist when capturing or applying a recipe. Do
# not admit arbitrary settings, filenames, framing or per-photo corrections.
_NUMBERS = {
    'strength': (0, 3, .05), 'grain': (0, 2, .05), 'crossover': (0, 200), 'variation': (1, 12),
    'scan_amount': (0, 200), 'scan_color': _PERCENT, 'scan_size': (40, 250), 'scan_roughness': _PERCENT,
    'scan_seed': (0, 9999), 'spectral_amount': _PERCENT, 'chemistry': (0, 200),
    'halo_amount': (0, 200), 'halo_radius': (10, 150), 'halo_threshold': (0, 4, .1),
    'halo_tint': _PERCENT, 'bloom': _PERCENT, 'diffusion': _PERCENT,
    'scanner_amount': _PERCENT, 'paper_amount': _PERCENT, 'paper_ev': (-2, 2, .1),
    'paper_contrast': _SIGNED, 'paper_enlargement': (1, 16), 'paper_yellow': (-50, 50),
    'paper_magenta': (-50, 50), 'filter_strength': _PERCENT, 'tone_amount': _PERCENT,
    'black_point': _SIGNED, 'white_point': _SIGNED, 'print_contrast': _SIGNED,
    'print_toe': _SIGNED, 'print_shoulder': _SIGNED, 'print_fade': _PERCENT,
    **{key: value[1:] for key, value in STRUCTURE.items()},
    **{key: _SIGNED for key in DENSITY_FIELDS},
    'scatter_amount': (0, 200), 'scatter_radius': (25, 200), 'scatter_color': _PERCENT,
    'scatter_backing': _PERCENT, 'scatter_threshold': (-2, 4),
    'lab_ei': (-2, 2, .1), 'lab_process': (-2, 2), 'lab_compensation': _PERCENT,
    'lab_balance': _PERCENT, 'lab_red': (-25, 25), 'lab_green': (-25, 25), 'lab_blue': (-25, 25),
    'calibration_amount': _PERCENT, 'calibration_stock': _PERCENT,
}
_IR = {'ir_balance': _SIGNED, 'ir_gain': (-2, 2, .1), 'ir_separation': (0, 200, 5)}
_LIGHT = dict.fromkeys(('contrast', 'vibrance', 'saturation', 'clarity', 'texture', 'gradation',
                        'microcontrast', 'grade_balance'), _SIGNED)
_LIGHT.update(exposure=(-4, 4, .1), shadows=(-2, 2, .05), highlights=(-2, 2, .05),
              highlight_color=_PERCENT, grade_strength=_PERCENT, grade_overlap=_PERCENT)
_FLAGS = frozenset('''grainEnabled interlayer scan_enabled spectral filter_compensate
    structure_on response_on glow_on scatter_on lab_on density_on scanner_on paper_on print_on mono_on
    calibration_on'''.split())
_GRADE_FLAGS = frozenset(('auto', 'retention_on', 'grade_on', 'mixer_on'))
_CHOICES = {
    'emulsion': ('classic', 'auto', 'full'), 'film_scale': ('645', '35mm'),
    'development': ('normal', 'under', 'push', 'over', 'pull'),
    'halation': ('stock', 'custom', 'off'), 'scanner': SCANNERS, 'paper': PAPERS,
    'print_tone': ('neutral', 'warm', 'selenium'), 'spectral_light': LIGHTS,
    'lab_mode': ('off', 'auto', 'locked'),
    'mono_filter': ('none', 'yellow', 'orange', 'red', 'green', 'blue'),
}
_IR_FILTERS = ('15', '16', '21', 'river', 'garden', 'classic')
_FIELDS = dict(stock=sorted(set(_NUMBERS) | _FLAGS | set(_CHOICES) | {'tone_curve', 'lab_lock', 'calibration_curve'}),
               signature=sorted(set(_LIGHT) | _GRADE_FLAGS | {'grade_hues', 'grade_amounts', 'hsl'}),
               ir=sorted(set(_IR) | {'ir_filter'}))


def _name(value):
    if not isinstance(value, str) or not value.isprintable() or not 1 <= len(value.strip()) <= 64:
        raise ValueError('Enter a name between 1 and 64 characters.')
    return value.strip()


def _number(key, value, bounds):
    lo, hi, *step = bounds
    if (type(value) in (int, float) and lo <= value <= hi
            and (abs(value / step[0] - round(value / step[0])) < 1e-6 if step else value == int(value))):
        return
    raise ValueError(f'Check the {key.replace("_", " ")} setting.')


def _triple(key, values, bounds):
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError('Use three numbers per color adjustment.')
    for value, limits in zip(values, bounds):
        _number(key, value, limits)


def validate_recipe(recipe):
    """Validate a portable file before import, replacement or application."""
    if (not isinstance(recipe, dict) or recipe.keys() != {'format', 'version', 'kind', 'stock', 'name', 'settings'}
            or recipe['format'] != FORMAT or type(recipe['version']) is not int or recipe['version'] != VERSION
            or recipe['kind'] not in ('stock', 'signature')):
        raise ValueError('Choose a Digital Film look exported from the film library.')
    name = _name(recipe['name'])
    stock, settings = recipe['stock'], recipe['settings']
    if not isinstance(stock, str) or stock not in STOCKS:
        raise ValueError('This base film is unavailable.')
    keys = set(_FIELDS['stock'])
    if recipe['kind'] == 'signature':
        keys.update(_FIELDS['signature'])
    if STOCKS[stock].infrared:
        keys.update(_FIELDS['ir'])
    if not isinstance(settings, dict) or settings.keys() - keys:
        raise ValueError('This look contains unsupported settings.')
    for key, value in settings.items():
        if key in _FLAGS or key in _GRADE_FLAGS:
            if type(value) is not bool:
                raise ValueError('Invalid switch in this look.')
        elif key in _CHOICES or key == 'ir_filter':
            if not isinstance(value, str) or value not in _CHOICES.get(key, _IR_FILTERS):
                raise ValueError(f'Unsupported {key.replace("_", " ")} setting.')
        elif key in _NUMBERS or key in _LIGHT or key in _IR:
            _number(key, value, _NUMBERS.get(key) or _LIGHT.get(key) or _IR[key])
        elif key == 'hsl':
            if not isinstance(value, list) or len(value) != 8:
                raise ValueError('Include all eight HSL bands.')
            for row in value:
                _triple(key, row, ((-60, 60), _SIGNED, _SIGNED))
        elif key in ('grade_hues', 'grade_amounts'):
            _triple(key, value, ((0, 359) if key == 'grade_hues' else _PERCENT,) * 3)
    parse_points(settings.get('tone_curve', []))
    lab_settings(settings)
    calibration_settings(settings)
    return dict(recipe, name=name)


class FilmLibrary:
    """One atomic document per look. Requests supply only opaque local ids."""
    def __init__(self, directory):
        self.directory = Path(directory)

    def _read(self, path):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > _LIMIT:
            raise ValueError('Invalid saved look.')
        content = path.read_bytes()
        return dict(id=path.stem, revision=sha256(content).hexdigest(),
                    recipe=validate_recipe(json.loads(content)))

    def _list(self):
        items = []
        invalid = 0
        for path in self.directory.glob('*.json'):
            if _ID.fullmatch(path.stem):
                try:
                    items.append(self._read(path))
                except (OSError, ValueError, RecursionError):
                    invalid += 1
        items.sort(key=lambda item: item['recipe']['name'].casefold())
        return dict(items=items, invalid=invalid, fields=_FIELDS, curated=CURATED, format=FORMAT, version=VERSION)

    def handle(self, data):
        op = data.get('op')
        if op == 'list':
            return self._list()
        if op not in ('save', 'update', 'rename', 'delete'):
            raise ValueError('Unsupported film library action.')
        if op == 'save':
            path = self.directory / (secrets.token_hex(16) + '.json')
        else:
            key = data.get('id')
            if not isinstance(key, str) or not _ID.fullmatch(key):
                raise ValueError('Select a saved look.')
            path = self.directory / (key + '.json')
            try:
                current = self._read(path)
            except (OSError, ValueError):
                raise ValueError('This look is unavailable. Reopen the film library.') from None
            if data.get('revision') != current['revision']:
                raise ValueError('This look changed. Reopen the film library to see the latest version.')
            if op == 'delete':
                path.unlink()
                return self._list()
        if op == 'rename':
            recipe = dict(current['recipe'], name=_name(data.get('name')))
        else:
            recipe = validate_recipe(data.get('recipe'))
        state = self._list()
        for item in state['items']:
            if item['id'] != path.stem and item['recipe']['name'].casefold() == recipe['name'].casefold():
                raise ValueError('A look already uses that name. Choose another name.')
        content = json.dumps(recipe, allow_nan=False, separators=(',', ':')).encode('utf-8')
        if len(content) > _LIMIT:
            raise ValueError('This look exceeds 32 KiB.')
        self.directory.mkdir(parents=True, exist_ok=True)
        file = NamedTemporaryFile(dir=self.directory, delete=False)
        temp = Path(file.name)
        try:
            with file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return dict(self._list(), selected=path.stem)
