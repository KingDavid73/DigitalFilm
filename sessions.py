"""User-saved editing sessions. Browsing and virtual copies never write files."""
from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from tempfile import NamedTemporaryFile

from emulsion import structure_settings
from film_density import DENSITY_FIELDS, density_settings
from film_calibration import calibration_settings
from film_lab import lab_settings
from optics import scatter_settings
from imaging import FORMATS
from film_effects import EFFECT_CHOICES, EFFECT_RANGES, effect_settings
from local_light import LocalLight, Mask
from optical_print import PAPERS, paper_settings
from film_response import LIGHTS, response_settings
from print_curve import parse_points
from repairs import parse_repairs
from stocks import STOCKS
from straighten import parse_crop
from virtual_scanner import SCANNERS, scanner_settings


MAX_SESSION_BYTES = 20 * 1024**2
_ID = re.compile('[0-9a-f]{32}')


def _encode(data):
    return json.dumps(data, allow_nan=False, separators=(',', ':')).encode('utf-8')


def _name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 80 or not value.isprintable():
        raise ValueError('Enter a session name of 1 to 80 characters.')
    return value.strip()


def _select(ids, mapping):
    if not isinstance(ids, list):
        raise ValueError('Invalid session selection.')
    return list(dict.fromkeys(mapping[k] for k in ids if isinstance(k, str) and k in mapping))


def _stamp(path):
    if path.suffix.lower() not in FORMATS or not path.is_absolute() or not path.is_file():
        raise ValueError('Photo unavailable.')
    if path.is_symlink() or path.resolve(strict=True) != path:
        raise ValueError('Photo location changed.')
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def _validate_edit(edit):
    """Reject malformed nested controls before they can be saved and restored."""
    if not isinstance(edit, dict) or edit.get('base', 'film') not in ('film', 'clean', 'camera'):
        raise ValueError('Invalid photo edit.')
    structure_settings(edit)
    density_settings(edit)
    scatter_settings(edit)
    lab_settings(edit)
    calibration_settings(edit)
    response_settings(edit)
    scanner_settings(edit)
    if type(edit.get('scanner_on', True)) is not bool:
        raise ValueError('Choose whether to use the virtual scanner.')
    paper_settings(edit)
    if type(edit.get('paper_on', True)) is not bool:
        raise ValueError('Choose whether to use photographic paper.')
    effect_settings(edit)
    LocalLight.from_data(edit)
    parse_crop(edit.get('crop'))
    parse_repairs(edit.get('repairs', []))
    parse_points(edit.get('tone_curve', []))
    for name in ('standard', 'ir'):
        if name not in edit:
            continue
        profile = edit[name]
        stock = profile.get('stock') if isinstance(profile, dict) else None
        if (not isinstance(stock, str) or stock not in STOCKS
                or bool(STOCKS[stock].infrared) != (name == 'ir')
                or type(profile.get('tint')) not in (float, int)
                or type(profile.get('temperature')) not in (float, int, type(None))):
            raise ValueError('Invalid film profile.')

    def triple(values):
        return isinstance(values, list) and len(values) == 3 and all(type(v) in (int, float) for v in values)

    bands = edit.get('hsl', [[0, 0, 0]] * 8)
    if (not isinstance(bands, list) or len(bands) != 8 or not all(map(triple, bands))
            or not all(triple(edit[k]) for k in ('grade_hues', 'grade_amounts') if k in edit)):
        raise ValueError('Invalid color controls.')
    compound = {'hsl', 'grade_hues', 'grade_amounts', 'masks', 'repairs', 'brush', 'studio',
                'crop', 'tone_curve', 'standard', 'ir', 'lab_lock', 'calibration_curve'}
    for key in edit.keys() - compound:
        if isinstance(edit[key], (dict, list)) or key.startswith('__'):
            raise ValueError('Invalid adjustment.')


# A pin is the accepted surface of a preview request, never the response
# object. The editor will also validate every setting against the active
# camera/mode and render a fresh preview before allowing Apply.
_PIN_SCALARS = frozenset("""
    auto exposure shadows highlights contrast clarity texture gradation microcontrast
    temperature tint vibrance saturation sharpen denoise strength grain crossover
    grain_size grain_clump grain_tone dye_spread film_detail
    interlayer variation scan_enabled scan_amount scan_color scan_size scan_roughness scanner_amount
    chemistry spectral_amount
    scatter_amount scatter_radius scatter_color scatter_backing scatter_threshold
    lab_ei lab_process lab_compensation lab_balance lab_red lab_green lab_blue
    calibration_stock calibration_amount
    paper_amount paper_ev paper_yellow paper_magenta paper_contrast paper_enlargement
    vignette vignette_midpoint vignette_roundness vignette_feather vignette_protect
    post_vignette post_midpoint post_roundness post_feather highlight_color
    grade_balance grade_overlap grade_strength halo_amount halo_radius halo_threshold
    halo_tint bloom diffusion black_point white_point print_contrast print_fade
    print_shoulder print_toe glare defringe_green defringe_purple spectral
    filter_strength filter_compensate tone_amount ir_balance ir_gain ir_separation
""".split()) | frozenset(DENSITY_FIELDS) | frozenset(EFFECT_RANGES) | {'border_labels'}
_PIN_CHOICES = {
    **EFFECT_CHOICES,
    'base': ('film', 'clean', 'camera'), 'stock': STOCKS,
    'lab_mode': ('off', 'auto', 'locked'),
    'scanner': SCANNERS, 'paper': PAPERS, 'spectral_light': LIGHTS,
    'film_scale': ('35mm', '645'), 'emulsion': ('classic', 'auto', 'full'),
    'halation': ('stock', 'custom', 'off'), 'development': ('normal', 'under', 'push', 'over', 'pull'),
    'mono_filter': ('none', 'yellow', 'orange', 'red', 'green', 'blue'),
    'print_tone': ('neutral', 'warm', 'selenium'), 'ir_filter': ('15', '16', '21', 'river', 'garden', 'classic')
}


def _check_intent(record):
    limits = dict(intent=1500, protect=600, feedback=800)
    if (not isinstance(record, dict) or record.keys() - limits.keys() - {'pinned', 'regions'}
            or any(not isinstance(record.get(k, ''), str) or len(record.get(k, '')) > limit
                   for k, limit in limits.items())):
        raise ValueError('Invalid edit brief.')
    regions = record.get('regions', [])
    if not isinstance(regions, list) or len(regions) > 12:
        raise ValueError('Invalid marked areas.')
    for region in regions:
        if (not isinstance(region, dict) or region.keys() != {'x', 'y', 'w', 'h', 'note'}
                or not isinstance(region['note'], str) or len(region['note']) > 320
                or any(type(region[k]) not in (int, float) or not 0 <= region[k] <= 1
                       for k in ('x', 'y', 'w', 'h'))
                or not region['w'] or not region['h']
                or region['x'] + region['w'] > 1.000001 or region['y'] + region['h'] > 1.000001):
            raise ValueError('Invalid marked area.')
    pins = record.get('pinned', [])
    if not isinstance(pins, list) or len(pins) > 1:
        raise ValueError('Keep one pinned draft per photo.')
    for pin in pins:
        if (not isinstance(pin, dict) or pin.keys() != {'title', 'rationale', 'settings'}
                or any(not isinstance(pin[k], str) or not pin[k].strip() or len(pin[k]) > limit
                       for k, limit in [('title', 120), ('rationale', 2000)])):
            raise ValueError('Invalid pinned draft.')
        settings = pin['settings']
        if not isinstance(settings, dict) or not settings or len(_encode(settings)) > 256*1024:
            raise ValueError('Invalid pinned recipe.')
        for key, value in settings.items():
            if key in _PIN_SCALARS:
                if value is None and key in ('temperature', 'sharpen', 'denoise'):
                    continue
                if type(value) in (bool, int, float):
                    continue
            elif key in _PIN_CHOICES and isinstance(value, str) and value in _PIN_CHOICES[key]:
                continue
            elif key in ('lab_lock', 'calibration_curve', 'add_masks', 'add_brush', 'tone_curve', 'studio', 'hsl', 'grade_hues', 'grade_amounts'):
                continue
            raise ValueError('Unsupported setting in pinned draft.')
        patch = dict(settings)
        patch['masks'] = patch.pop('add_masks', [])
        patch['brush'] = patch.pop('add_brush', [])
        _validate_edit(patch)
        if any(mask.keys() - Mask.__annotations__.keys() for mask in patch['masks']):
            raise ValueError('Invalid pinned mask.')
    return record


class SessionStore:
    """The caller holds the Library lock. All paths originate in Library.items."""

    def __init__(self, library, folder):
        self.photos = library
        self.folder = Path(folder)
        self.copies = {}  # Photo ID -> virtual copy number. Originals have no entry.
        self.saved_ids = {}  # Current window ID -> stable per-variant session ID.

    def handle(self, action, data):
        if action == 'session-list':
            return self._list()
        if action == 'session-save':
            return self._save(data)
        if action == 'session-open':
            return self._open(data.get('id'))
        if action in ('virtual-copy', 'virtual-delete'):
            return self._virtual(data.get('id'), action == 'virtual-delete')
        raise ValueError('Unknown session action.')

    def _virtual(self, key, delete):
        lib = self.photos
        if not isinstance(key, str) or key != lib.current or key not in lib.items:
            raise ValueError('Select a photo first.')
        path = lib.items[key]
        siblings = [k for k, p in lib.items.items() if p == path]
        if delete:
            if key not in self.copies:
                raise ValueError('Only virtual copies can be removed.')
            lib.current = siblings[siblings.index(key) - 1]
            del lib.items[key], lib.ir_defaults[key], self.copies[key]
            self.saved_ids.pop(key, None)
        else:
            new = secrets.token_hex(8)
            self.copies[new] = 1 + max(self.copies.get(k, 0) for k in siblings)
            lib.ir_defaults[new] = lib.ir_defaults[key]
            # Keep variants together in both the filmstrip and batch exports.
            items = list(lib.items.items())
            items.insert(list(lib.items).index(siblings[-1]) + 1, (new, path))
            lib.items = dict(items)
            lib.current = new
        return lib.state()

    def _path(self, ident):
        if not isinstance(ident, str) or not _ID.fullmatch(ident):
            raise ValueError('Select a saved session.')
        return self.folder / (ident + '.json')

    def _key(self, create=False):
        # An edited or imported JSON document cannot authorize a new path.
        file = self.folder.parent / '.session-key'
        if create and not file.exists():
            with open(file, 'xb', opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
                stream.write(secrets.token_bytes(32))
        with file.open('rb') as stream:
            key = stream.read(33)
        if len(key) != 32:
            raise ValueError('Session key unavailable.')
        return key

    def _read(self, ident):
        file = self._path(ident)
        try:
            if file.is_symlink() or not file.is_file():
                raise ValueError()
            with file.open('rb') as stream:
                raw = stream.read(MAX_SESSION_BYTES + 1)
            if len(raw) > MAX_SESSION_BYTES:
                raise ValueError()
            doc = json.loads(raw)
            tag = doc.pop('signature')
            expected = hmac.digest(self._key(), _encode(doc), 'sha256').hex()
            if not hmac.compare_digest(tag, expected) or doc['id'] != ident or doc['version'] != 1:
                raise ValueError()
            return doc
        except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError) as error:
            raise ValueError('Session unavailable. It may be damaged or from another installation.') from error

    @staticmethod
    def _summary(doc):
        return {k: doc[k] for k in ('id', 'revision', 'name', 'saved')} | {
            'count': len(doc['photos']), 'rememberIntent': doc.get('rememberIntent') is True}

    def _list(self):
        rows = []
        skipped = 0
        for file in self.folder.glob('*.json'):
            if not _ID.fullmatch(file.stem):
                continue
            try:
                rows.append(self._summary(self._read(file.stem)))
            except ValueError:
                skipped += 1
        return dict(sessions=sorted(rows, key=lambda r: r['saved'], reverse=True), skipped=skipped)

    def _save(self, data):
        lib = self.photos
        ident = data.get('id')
        name = _name(data.get('name'))
        if ident is None:
            if any(row['name'].casefold() == name.casefold() for row in self._list()['sessions']):
                raise ValueError('That session already exists. Choose a different name.')
            ident = secrets.token_hex(16)
        else:
            previous = self._read(ident)
            if previous['revision'] != data.get('revision') or previous['name'] != name:
                raise ValueError('This session was updated elsewhere. Use Save as to keep both versions.')

        edits = data.get('edits')
        output = data.get('output', {})
        if (not lib.items or lib.current != data.get('current') or not isinstance(edits, dict)
                or set(edits) != set(lib.items) or not isinstance(output, dict)):
            raise ValueError('The open photos changed. Try saving again.')
        if type(output.get('master_negative', False)) is not bool:
            raise ValueError('Choose a film render mode for export.')
        remember = data.get('rememberIntent') is True
        intents = data.get('intents', {}) if remember else {}
        if not isinstance(intents, dict) or intents.keys() - lib.items.keys():
            raise ValueError('The photos in these edit briefs changed. Try saving again.')
        keys = {k: self.saved_ids.get(k, k) for k in lib.items}
        photos, stamps = [], {}
        scratch = Path(lib.scratch).resolve()
        for key, path in lib.items.items():
            if path.is_relative_to(scratch):
                raise ValueError('Dropped photos are temporary. Reopen the originals with Open photo '
                                 'in a fresh window to save a session.')
            try:
                if path not in stamps:
                    stamps[path] = _stamp(path)
            except (ValueError, OSError, RuntimeError) as error:
                raise ValueError(f'Reconnect the original photo before saving: {path.name}') from error
            _validate_edit(edits[key])
            item = dict(id=keys[key], path=str(path), stamp=stamps[path], ir=lib.ir_defaults[key],
                        copy=self.copies.get(key, 0), edit=edits[key])
            if key in intents:
                item['intent'] = _check_intent(intents[key])
            photos.append(item)
        doc = dict(version=1, id=ident, revision=secrets.token_hex(16), name=name,
                   saved=datetime.now(timezone.utc).isoformat(), current=keys[lib.current], photos=photos,
                   picks=_select(data.get('picks', []), keys), group=_select(data.get('group', []), keys),
                   output=output)
        if remember:
            doc['rememberIntent'] = True
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        doc['signature'] = hmac.digest(self._key(create=True), _encode(doc), 'sha256').hex()
        encoded = _encode(doc)
        if len(encoded) > MAX_SESSION_BYTES:
            raise ValueError('This session is too large. Save a smaller set of photos.')
        temp = NamedTemporaryFile(dir=self.folder, delete=False)
        try:
            with temp:
                temp.write(encoded)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp.name, self._path(ident))
        finally:
            Path(temp.name).unlink(missing_ok=True)
        return self._summary(doc)

    def _open(self, ident):
        lib = self.photos
        doc = self._read(ident)
        items, defaults, copies, ids, edits, intents = {}, {}, {}, {}, {}, {}
        missing, changed, stamps = [], [], {}
        for item in doc['photos']:
            path = Path(item['path'])
            try:
                if path not in stamps:
                    stamps[path] = _stamp(path)
            except (OSError, ValueError, RuntimeError):
                stamps[path] = None
            if stamps[path] is None:
                missing.append(path.name)
                continue
            if stamps[path] != item['stamp']:
                changed.append(path.name)
                continue
            key = ids[item['id']] = secrets.token_hex(8)
            items[key], defaults[key], edits[key] = path, item['ir'], item['edit']
            if doc.get('rememberIntent') is True and 'intent' in item:
                intents[key] = _check_intent(item['intent'])
            if item['copy']:
                copies[key] = item['copy']
        if not items:
            raise ValueError('All photos are missing or changed. Restore the originals and try again.')
        # Commit only after validation. No folder scan or RAW decode on restore.
        self.copies = copies
        self.saved_ids = {key: saved for saved, key in ids.items()}
        lib.items, lib.ir_defaults = items, defaults
        lib.current = ids.get(doc['current'], next(iter(items)))
        lib.browse_items.clear()
        lib.browse_name = lib.browse_error = ''
        lib.start_browsing = False
        lib.color_sample = lib.loaded = lib.frame = lib.camera_look = lib.rotated = lib.repaired = None
        return lib.state() | dict(session=self._summary(doc), edits=edits, output=doc['output'], intents=intents,
                                  picks=_select(doc['picks'], ids), group=_select(doc['group'], ids),
                                  missing=missing, changed=changed)
