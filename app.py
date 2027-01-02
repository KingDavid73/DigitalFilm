"""Local desktop entry point. Only selections made in the app are accessible."""
import base64
import io
import json
import shlex
import math
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote
import webbrowser

# Avoid oversubscription for small 3x3 matrix multiplies and 51 MP demosaicing.
os.environ.setdefault('OMP_NUM_THREADS', '6')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')

import numpy as np

from imaging import display_rgb, ColorPreview, FORMATS, Frame, jpeg, save_photo, size_for
from browse_preview import preview as browse_preview
from development import DEVELOPMENT
from film_response import response_settings
from emulsion import structure_settings
from film_density import density_graph, density_settings
from film_calibration import calibration_settings, stock_info
from film_lab import lab_settings
from film_library import FilmLibrary
from optics import scatter_settings
from export_sizes import PRESETS, plan
from film_effects import effect_settings, film_layout
from virtual_scanner import scanner_settings
from optical_print import paper_settings
from gpu_manager import GpuManager
from local_light import LocalLight
from lens_tools import LensTools
from straighten import crop_box, crop_size, parse_crop, rotate
from monochrome import FILTERS, PRINT_TONES
from print_curve import preview_curve
from portra import Adjustments, FILM_WIDTH_UM
from stocks import STOCKS
from sessions import SessionStore
from references import MAX_REFERENCE_BYTES, reference_preview, describe_preview
from codex_bridge import Bridge
from identity import DISPLAY_NAME
from raw_formats import is_raw, PHOTO_FILTER, RAW_FORMATS
from intent_client import ChatEditor
from repairs import parse_repairs, repair_pixels, sensor_info, map_dust

ROOT = Path(__file__).resolve().parent
VERSION = re.fullmatch(r'!define VERSION "(\d+\.\d+\.\d+)"',
                       (ROOT / 'packaging' / 'version.nsh').read_text(encoding='ascii').strip())[1]


def sample_folders():
    """Allow a nested ZIP extraction and a redirected Windows Desktop."""
    yield ROOT / 'sample images'
    yield ROOT.parent / 'sample images'
    if ROOT.parent.parent.name.casefold() == 'digital film':
        yield ROOT.parent.parent / 'sample images'
    if sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
                desktop = Path(os.path.expandvars(winreg.QueryValueEx(key, 'Desktop')[0]))
            yield desktop / 'Digital Film' / 'sample images'
        except OSError:
            pass
        yield Path.home() / 'Desktop' / 'Digital Film' / 'sample images'


def choose(folder=False, export=False, initial=None):
    import tkinter as tk
    from tkinter import filedialog
    window = tk.Tk()
    window.withdraw()
    window.attributes('-topmost', True)
    initial = initial or next((p for p in sample_folders() if p.is_dir()), Path.home())
    if folder:
        choice = filedialog.askdirectory(parent=window, title="Choose export folder" if export else "Browse a photo folder",
                                         initialdir=str(initial), mustexist=True)
        print(json.dumps(choice or None))
    else:
        names = filedialog.askopenfilenames(
            parent=window, title="Open photos in " + DISPLAY_NAME,
            initialdir=str(initial),
            filetypes=[('Photographs', PHOTO_FILTER + tuple(x.upper() for x in PHOTO_FILTER)),
                       ('All files', '*.*')])
        print(json.dumps(list(names)))
    window.destroy()


def choose_files(initial=None):
    # Keep the development launcher's Tk dialog on its own main thread.
    dialog = subprocess.run([sys.executable, str(ROOT / 'app.py'), '--choose', *([str(initial)] if initial else [])],
                            capture_output=True)
    if dialog.returncode:
        raise ValueError('Could not open the system file chooser. Drop a photo in the window.')
    return json.loads(dialog.stdout)


def choose_folder(export=False, *, initial=None):
    flag = '--export-folder' if export else '--choose-folder'
    dialog = subprocess.run([sys.executable, str(ROOT / 'app.py'), flag, *([str(initial)] if initial else [])],
                            capture_output=True)
    if dialog.returncode:
        raise ValueError('Could not open the folder chooser. Try the Digital Film shortcut.')
    return json.loads(dialog.stdout)


def number(data, key, default, lo, hi, integer=False):
    value = data.get(key, default)
    if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f'{key} must be between {lo} and {hi}.')
    if integer and value != int(value):
        raise ValueError(f'{key} needs a whole number.')
    return int(value) if integer else float(value)


def optional_switch(data, key):
    value = data.get(key)
    if value is not None and type(value) is not bool:
        raise ValueError(f'{key} must be on or off.')
    return value


def darkroom_settings(data):
    """Validate the same darkroom controls for previews, stock comparisons and exports."""
    result = {}
    for key, choices in (('halation', ('stock', 'off', 'custom')),
                         ('mono_filter', FILTERS), ('print_tone', PRINT_TONES)):
        value = data.get(key, choices[0])
        if value not in choices:
            raise ValueError(f'Choose an available {key.replace("_", " ")} option.')
        result[key] = value
    for key in ('black_point', 'white_point', 'print_toe', 'print_contrast', 'print_shoulder'):
        result[key] = number(data, key, 0, -100, 100, True)
    for key in ('print_fade', 'bloom', 'diffusion'):
        result[key] = number(data, key, 0, 0, 100, True)
    from print_curve import parse_points
    if 'tone_curve' in data:
        result['tone_curve'] = parse_points(data['tone_curve'])
    return dict(result,
                halo_amount=number(data, 'halo_amount', 70, 0, 200, True),
                halo_radius=number(data, 'halo_radius', 55, 10, 150, True),
                halo_threshold=number(data, 'halo_threshold', 1.5, 0, 4),
                halo_tint=number(data, 'halo_tint', 85, 0, 100, True),
                filter_strength=number(data, 'filter_strength', 100, 0, 100, True),
                filter_compensate=optional_switch(data, 'filter_compensate') is not False,
                tone_amount=number(data, 'tone_amount', 60, 0, 100, True))


def color_settings(data):
    """Validate compact wheel and mixer arrays before decoding a photo."""
    def vector(key, values, limits):
        if not isinstance(values, (list, tuple)) or len(values) != 3:
            raise ValueError(f'{key} needs three values.')
        return tuple(number({key: v}, key, None, low, high, True)
                     for v, (low, high) in zip(values, limits))

    hsl = data.get('hsl', Adjustments.hsl)
    if not isinstance(hsl, (list, tuple)) or len(hsl) != 8:
        raise ValueError('HSL needs eight color ranges.')
    return dict(
        highlight_color=number(data, 'highlight_color', 0, 0, 100, True),
        grade_hues=vector('grade_hues', data.get('grade_hues', Adjustments.grade_hues), [(0, 359)] * 3),
        grade_amounts=vector('grade_amounts', data.get('grade_amounts', Adjustments.grade_amounts),
                             [(0, 100)] * 3),
        grade_balance=number(data, 'grade_balance', 0, -100, 100, True),
        grade_overlap=number(data, 'grade_overlap', 50, 0, 100, True),
        grade_strength=number(data, 'grade_strength', 100, 0, 100, True),
        hsl=tuple(vector('HSL', row, [(-60, 60), (-100, 100), (-100, 100)]) for row in hsl))


def without_group(settings, group):
    """Use the same stock and seed, replacing only the selected effect."""
    if group == 'effects':
        return replace(settings, leak_style='off', roll_side='off')
    if group == 'retention':
        return replace(settings, highlight_color=0)
    if group == 'grade':
        return replace(settings, grade_strength=0)
    if group == 'mixer':
        return replace(settings, hsl=Adjustments.hsl)
    if group == 'scatter':
        return replace(settings, **scatter_settings({}))
    if group == 'lab':
        return replace(settings, **lab_settings({}))
    if group == 'calibration':
        return replace(settings, **calibration_settings({}))
    if group == 'glow':
        return replace(settings, halation='stock', bloom=0, diffusion=0)
    if group == 'density':
        return replace(settings, **density_settings({}))
    if group == 'film_curve':
        return replace(settings, film_toe=0, film_midtones=0, film_shoulder=0)
    if group == 'density_color':
        return replace(settings, density_color=0)
    if group == 'density_detail':
        return replace(settings, density_detail=0)
    if group == 'structure':
        return replace(settings, **structure_settings({}))
    if group == 'morphology':
        return replace(settings, grain_size=100, grain_clump=0, grain_tone=0)
    if group == 'film_detail':
        return replace(settings, dye_spread=0, film_detail=0)
    if group == 'chemistry':
        return replace(settings, chemistry=0)
    if group == 'spectrum':
        return replace(settings, spectral_light='original')
    if group == 'response':
        return replace(settings, spectral_light='original', chemistry=0)
    if group == 'paper':
        return replace(settings, paper='off')
    if group == 'scanner':
        return replace(settings, scanner='original')
    if group == 'print':
        return replace(settings, black_point=0, white_point=0, print_toe=0,
                       print_contrast=0, print_shoulder=0, print_fade=0, tone_curve=())
    if group == 'mono':
        return replace(settings, mono_filter='none', print_tone='neutral')
    raise ValueError('Choose a darkroom group to compare.')


def xe1_default(path):
    """Local camera preference. RAF headers identify bodies, never the filter."""
    if path.suffix.lower() != '.raf':
        return False
    try:
        with path.open('rb') as source:
            header = source.read(48)
        return (header.startswith(b'FUJIFILMCCD-RAW') and
                header[28:48].split(b'\0')[0].strip().upper() == b'X-E1')
    except OSError:
        return False


def codex_setup():
    """Return a fixed local invocation. Never include a server URL or pairing secret."""
    runtime = Path(sys.executable)
    if runtime.name.lower() == 'pythonw.exe':
        runtime = runtime.with_name('python.exe')
    args = ['-I', '-B', str(ROOT / 'film_mcp.py')]
    argv = [str(runtime), *args]
    if sys.platform == 'win32':
        command = ' '.join("'" + part.replace("'", "''") + "'" for part in argv)
    else:
        command = shlex.join(argv)
    return dict(command=str(runtime), args=args, setup='codex mcp add digitalfilm -- ' + command)


class DestinationError(ValueError):
    """A failed export can be retried after reconnecting or changing folders."""


def preference_path():
    if sys.platform == 'win32':
        root = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local'))
    else:
        root = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config'))
    return root / 'Digital Film' / 'export-folder.json'


class Destination:
    def __init__(self, file):
        self.file = file
        self.folder = None
        self.invalid = False
        if file is not None:
            try:
                value = json.loads(file.read_text(encoding='utf-8'))
                if not isinstance(value, str) or not Path(value).is_absolute() or chr(0) in value:
                    raise ValueError()
                self.folder = Path(value)
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                self.invalid = True

    def change(self, folder):
        # Only the native chooser supplies a path. Commit the preference
        # before updating the editor so a failed change keeps the old choice.
        if folder is None:
            self.file.unlink(missing_ok=True)
        else:
            folder = Path(folder)
            self.check(folder)
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.file.parent, delete=False) as handle:
                temp = Path(handle.name)
            try:
                temp.write_text(json.dumps(str(folder)), encoding='utf-8')
                os.replace(temp, self.file)
            finally:
                temp.unlink(missing_ok=True)
        self.folder = folder
        self.invalid = False

    @staticmethod
    def check(folder):
        try:
            if not folder.is_absolute() or not folder.is_dir():
                raise DestinationError(f'Export folder unavailable — {folder}')
            with tempfile.NamedTemporaryFile(dir=folder, prefix='.digital-film-'):
                pass
        except OSError as error:
            raise DestinationError(f'Cannot write to {folder}. {error}') from error

    def info(self):
        return dict(folder=str(self.folder) if self.folder else None, invalid=self.invalid)

    def resolve(self, default):
        if self.invalid:
            raise DestinationError('Cannot read the saved location. Choose a folder or use the default.')
        if self.folder:
            self.check(self.folder)
            return self.folder
        return default


class SourceLocation(Destination):
    """Remember a source independently of the export destination; read-only is fine."""
    @staticmethod
    def check(folder):
        if not folder.is_absolute() or not folder.is_dir():
            raise ValueError('Photo folder unavailable.')

    def remember(self, folder):
        if self.file is None:
            self.folder = Path(folder)
            return
        try:
            self.change(folder)
        except (ValueError, OSError):
            # A read-only preference directory must not block photo browsing.
            self.folder = Path(folder)

    def initial(self):
        return available_folder(self.folder)


def available_folder(folder):
    try:
        return folder if folder and folder.is_dir() else None
    except OSError:
        return None


class Library:
    def __init__(self, paths, scratch, drop_folder=None, preference=None):
        self.destination = Destination(preference)
        self.gpu = GpuManager(preference.with_name('acceleration.json') if preference else None)
        self.source = SourceLocation(preference.with_name("source-folder.json") if preference else None)
        self.items = {}
        self.ir_defaults = {}
        self.current = None
        self.scratch = scratch
        self.drop_folder = drop_folder or (ROOT / 'Developed')
        self.exports = {}
        self.color_sample = None
        self.loaded = None
        self.frame = None
        self.camera_look = self.rotated = self.repaired = None
        self.films = FilmLibrary((preference or preference_path()).with_name('film-library'))
        self.sessions = SessionStore(self, (preference or preference_path()).with_name('sessions'))
        self.lock = threading.Lock()
        # Only the active folder's names and opaque IDs live here. No RAW
        # headers, editor settings or thumbnail databases at directory scan.
        self.browse_items = {}
        self.browse_name = ''
        self.start_browsing = False
        self.browse_error = ''
        paths = list(paths)
        if len(paths) == 1 and Path(paths[0]).is_dir():
            try:
                self.open_folder(paths[0])
                self.start_browsing = True
            except (OSError, ValueError) as error:
                self.browse_error = str(error)
            return
        if self.add(paths):
            self.source.remember(self.items[self.current].parent)
        if not self.items:
            for folder in sample_folders():
                try:
                    paths = sorted(folder.iterdir(), key=lambda f: (not is_raw(f), f.name.lower()))
                except OSError:
                    continue
                self.add(paths)
                if self.items:
                    self.current = next((k for k, ir in self.ir_defaults.items() if ir), self.current)
                    break

    def open_folder(self, folder):
        root = Path(folder).resolve(strict=True)
        def order(path):
            return [int(s) if s.isdigit() and s.isascii() else s
                    for s in re.split(r'([0-9]+)', path.name.casefold())]

        paths = sorted((p for p in root.iterdir() if not p.name.startswith('.')
                        and p.suffix.lower() in FORMATS and not p.is_symlink() and p.is_file()),
                       key=order)
        if not paths:
            raise ValueError('No photos found here. Choose a folder containing RAW, JPEG, TIFF or PNG files.')
        known = {}
        for key, path in self.items.items():
            known.setdefault(path, key)  # Prefer the master over a virtual copy.
        self.browse_items = {known.get(p) or secrets.token_hex(8): p for p in paths}
        self.browse_name = root.name or str(root)
        self.source.remember(root)
        return self.browser()

    def browser(self):
        return dict(name=self.browse_name, files=[
            dict(id=k, name=p.name, raw=is_raw(p))
            for k, p in self.browse_items.items()])

    def browse_path(self, key):
        if not isinstance(key, str):
            raise ValueError('Choose a photo to browse.')
        path = self.browse_items.get(key) or self.items.get(key)
        if not path or path.is_symlink() or not path.is_file():
            raise ValueError('Photo unavailable. Choose another photo or reopen the folder.')
        return path

    def edit_browsed(self, key):
        path = self.browse_path(key)
        if key not in self.items:
            self.items[key] = path
            self.ir_defaults[key] = xe1_default(path)
        self.current = key
        self.start_browsing = False

    def add_targets(self, ids):
        """Register selected browser entries without changing the reference or decoding RAWs."""
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 200
                or any(not isinstance(key, str) for key in ids)):
            raise ValueError('Select 1 to 200 photos at a time.')
        files, skipped = [], []
        for key in dict.fromkeys(ids):
            try:
                path = self.browse_path(key)
            except (ValueError, OSError):
                skipped.append(key)
                continue
            if key not in self.items:
                self.items[key] = path
                self.ir_defaults[key] = xe1_default(path)
            files.append(self.describe(key))
        return dict(files=files, skipped=skipped)

    def describe(self, key):
        path = self.items[key]
        copy = self.sessions.copies.get(key, 0)
        name = f'{path.name} · Copy {copy}' if copy else path.name
        item = dict(id=key, name=name, raw=is_raw(path), irDefault=self.ir_defaults[key])
        if item['raw'] and path.suffix.lower() != '.raf':
            item['visibleOnly'] = True
        if copy:
            item['copy'] = copy
        return item

    def inspect(self, data):
        # Use the same oriented sensor pixels as the editor. Bypass the film,
        # all per-photo edits and any export resize, even after an edit.
        key = data.get('id')
        path = self.browse_path(key)
        w = number(data, 'width', 1600, 1, 8192, True)
        h = number(data, 'height', 1000, 1, 8192, True)
        detail = None
        if data.get('native') is True:
            if w * h > 18_000_000:
                raise ValueError('Reduce the window size to inspect at 100%.')
            detail = (number(data, 'x', .5, 0, 1), number(data, 'y', .5, 0, 1), w, h)
        frame = self.load_frame(key, path, False)
        width, height = size_for(frame.pixels.shape, 0)
        limit = min(5120, max(1, round(min(w / width, h / height) * max(width, height))))
        # Only one arbitrary-size buffer survives a series of window resizes.
        pixels = frame.photo(Adjustments(strength=0, grain=0), edge=0 if detail else limit,
                             preview=True, before=True, detail=detail, preview_limit=5120)
        output = io.BytesIO()
        jpeg(pixels, output, 98)
        return output.getvalue(), {'X-Source': 'RAW conversion' if frame.is_raw else 'Original',
                                   'X-Size': f'{width} x {height}'}

    def add(self, paths):
        first = None
        for path in paths:
            path = Path(path).resolve()
            if not path.is_file() or path.suffix.lower() not in FORMATS:
                continue
            key = next((k for k, item in self.items.items() if item == path), None)
            if key is None:
                key = next((k for k, p in self.browse_items.items() if p == path), None) or secrets.token_hex(8)
                self.items[key] = path
            self.ir_defaults[key] = xe1_default(path)
            first = first or key
        if first:
            self.current = first
        return first

    def state(self, initial=False):
        result = dict(version=VERSION, displayName=DISPLAY_NAME, destination=self.destination.info(), files=[self.describe(k) for k in self.items],
                      current=self.current, stocks=[dict(s.metadata(k), gray_card=stock_info(k))
                                                   for k, s in STOCKS.items()])
        if initial:
            result.update(rawFormats=sorted(RAW_FORMATS), browser=self.browser(), presets=PRESETS, startBrowsing=self.start_browsing,
                          browseError=self.browse_error)
        return result

    def get_photo(self, key, infrared=False):
        if key not in self.items:
            raise ValueError('Reopen the photo to start a new session.')
        path = self.items[key]
        return path, self.load_frame(key, path, infrared)

    def load_frame(self, key, path, infrared):
        info = path.stat()
        stamp = (path, info.st_mtime_ns, info.st_size, infrared)
        if stamp != self.loaded:
            self.frame = self.camera_look = self.rotated = self.repaired = None
            self.loaded = None
            self.frame = Frame.open(path, infrared=infrared)
            self.loaded = stamp
        return self.frame

    def transfer_dust(self, data):
        ids, source = data.get('ids'), data.get('id')
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 200 or
                any(not isinstance(k, str) for k in ids) or source not in self.items):
            raise ValueError('Choose a source and up to 200 targets.')
        spots = data.get('repairs')
        parse_repairs(spots)
        if not spots or any(r.get('kind') != 'dust' or r.get('enabled') is False for r in spots):
            raise ValueError('Only active sensor dust spots can be applied to other photos.')
        sensor = sensor_info(self.browse_path(source))
        if not sensor:
            raise ValueError('Choose a source RAW file with sensor information.')
        results = {}
        for key in dict.fromkeys(ids):
            if key not in self.items or key == source:
                continue
            try:
                target = sensor_info(self.browse_path(key))
                results[key] = map_dust(spots, sensor, target)
            except (ValueError, OSError):
                continue
        return results

    def repair_frame(self, frame, spec):
        # Work once in oriented source coordinates. Geometry and preview
        # caches are specific to these pixels, even for the same crop.
        if not spec:
            return frame, []
        if self.repaired is None or spec != self.repaired[0]:
            self.repaired = self.rotated = None
            pixels, sources = repair_pixels(frame.pixels, spec)
            fixed = replace(frame, pixels=pixels, cache=None, previews={}, noise=None)
            self.repaired = (spec, fixed, sources)
        return self.repaired[1:]

    def straighten(self, frame, angle, crop=None):
        if not angle and crop is None:
            return frame
        geometry = (angle, crop, frame is self.frame)
        if self.rotated is None or self.rotated[0] != geometry:
            self.rotated = None
            # Reuse the original metering and grain seed. Never rotate an
            # earlier result, and never share its resize buffers.
            oriented = replace(frame, pixels=rotate(frame.pixels, angle, crop),
                               cache=None, previews={}, noise=None)
            self.rotated = (geometry, oriented)
        return self.rotated[1]

    def pick_color(self, data):
        """Read only the matching frame's pre-grade samples, even during rapid navigation."""
        from color_grade import pick_band
        if not self.color_sample or data.get('token') != self.color_sample[0]:
            raise ValueError('Preview changed. Pick the color again.')
        pixels = self.color_sample[1]
        h, w = pixels.shape[:2]
        x = min(w - 1, int(w * number(data, 'x', None, 0, 1)))
        y = min(h - 1, int(h * number(data, 'y', None, 0, 1)))
        return dict(band=pick_band(pixels[max(0, y-2):y+3, max(0, x-2):x+3]))

    def process(self, data, export, *, render_proof=False, pixels_only=False, comparison=None):
        base = data.get('base', 'film')
        if base not in ('clean', 'camera', 'film'):
            raise ValueError('Choose a starting look.')
        angle = number(data, 'angle', 0, -15, 15)
        crop = parse_crop(data.get('crop'))
        repairs = parse_repairs(data.get('repairs', []))
        lighting = LocalLight.from_data(data)
        lens = LensTools.from_data(data)
        preset = data.get('preset', '')
        if not isinstance(preset, str) or (preset and preset not in PRESETS):
            raise ValueError('Choose an available export size.')
        if preset and data.get('format') != 'jpeg':
            raise ValueError('Choose JPEG to use a platform size.')
        stock = data.get('stock', 'portra400')
        if stock not in STOCKS:
            raise ValueError('Select an available film stock.')
        if base != 'film':
            stock = 'portra400'
        ir = STOCKS[stock].infrared
        spot = ir and data.get('ir_x') is not None
        if ir and spot != (data.get('ir_y') is not None):
            raise ValueError('Pick a point inside the photograph.')
        ir_filter = data.get('ir_filter', '16')
        if ir_filter not in ('15', '16', '21', 'river', 'garden', 'classic'):
            raise ValueError('Select an available Aerochrome look.')
        emulsion = data.get('emulsion', 'classic')
        if emulsion not in ('classic', 'auto', 'full'):
            raise ValueError('Select an available emulsion mode.')
        film_scale = data.get('film_scale', '645')
        if not isinstance(film_scale, str) or film_scale not in FILM_WIDTH_UM:
            raise ValueError('Choose 645 or 35 mm film scale.')
        development = data.get('development', 'normal')
        if not isinstance(development, str) or development not in DEVELOPMENT:
            raise ValueError('Select an available Portra development setting.')
        if type(data.get('master_negative', False)) is not bool:
            raise ValueError('Choose a film render mode.')
        settings = Adjustments(
            **darkroom_settings(data), **color_settings(data), **effect_settings(data),
            **scanner_settings(data), **paper_settings(data), master_negative=data.get('master_negative', False),
            development=development, **response_settings(data), **structure_settings(data),
            **density_settings(data), **scatter_settings(data), **lab_settings(data),
            **calibration_settings(data),
            spectral=optional_switch(data, 'spectral') is True,
            crossover=number(data, 'crossover', 0, 0, 200, True),
            vibrance=number(data, 'vibrance', 0, -100, 100, True),
            emulsion=emulsion,
            film_scale=film_scale,
            interlayer=optional_switch(data, 'interlayer') is True,
            stock=stock,
            ir_filter=ir_filter,
            strength=number(data, 'strength', 1, 0, 3),
            variation=number(data, 'variation', 1, 1, 12, True),
            ir_separation=number(data, 'ir_separation', 100, 0, 200),
            ir_gain=number(data, 'ir_gain', 0, -2, 2),
            ir_balance=number(data, 'ir_balance', 0, -100, 100),
            ir_point=((number(data,'ir_x',None,0,1), number(data,'ir_y',None,0,1))
                      if spot else None),
            exposure=number(data, 'exposure', 0, -4, 4),
            contrast=number(data, 'contrast', 0, -100, 100, True),
            texture=number(data, 'texture', 0, -100, 100, True),
            clarity=number(data, 'clarity', 0, -100, 100, True),
            gradation=number(data, 'gradation', 0, -100, 100, True),
            microcontrast=number(data, 'microcontrast', 0, -100, 100, True),
            shadows=number(data, 'shadows', 0, -2, 2),
            highlights=number(data, 'highlights', 0, -2, 2),
            temperature=(None if data.get('temperature') is None
                         else number(data, 'temperature', None, 2000, 12000, True)),
            tint=number(data, 'tint', 0, -100, 100),
            saturation=number(data, 'saturation', 0, -100, 100),
            sharpen=optional_switch(data, 'sharpen'),
            denoise=optional_switch(data, 'denoise'),
            scan_enabled=optional_switch(data, 'scan_enabled') is True,
            scan_amount=number(data, 'scan_amount', 100, 0, 200, True),
            scan_size=number(data, 'scan_size', 100, 40, 250, True),
            scan_roughness=number(data, 'scan_roughness', 50, 0, 100, True),
            scan_color=number(data, 'scan_color', 20, 0, 100, True),
            scan_seed=number(data, 'scan_seed', 0, 0, 9999, True),
            grain=number(data, 'grain', 1, 0, 2), auto=data.get('auto', True) is True)
        edge = number(data, 'edge', 0, 0, 12000, True)
        if 0 < edge < 320:
            raise ValueError('Choose a long edge of at least 320 px or Full size.')
        intent = data.get('intent', 'master')
        if intent not in ('master', 'phone', 'monitor', 'glossy', 'matte'):
            raise ValueError('Choose an available viewing intent.')
        amount = number(data, 'amount', 2, 0, 3, True)
        inches = number(data, 'long_inches', 24, 4, 100)
        distance = number(data, 'distance_inches', 36, 6, 200)
        if export and not render_proof:
            source = self.items.get(data.get('id'))
            if source is None:
                raise ValueError('Reopen the photo to start a new session.')
            default = self.drop_folder if self.scratch in source.parents else source.parent / 'Developed'
            out = self.destination.resolve(default)
        path, frame = self.get_photo(data.get('id'), infrared=ir)
        before = not export and data.get('before') is True
        look = None
        if base != 'film':
            settings = replace(settings, strength=0., grain=0., scan_enabled=False)
            if before and base == 'clean':
                settings = Adjustments(strength=0, grain=0)
                lighting = lens = None
            if base == 'camera' and not before:
                if not frame.is_raw:
                    raise ValueError('Camera look needs a RAW file with an embedded camera preview.')
                if self.camera_look is None:
                    from camera_look import fit_camera
                    clean = frame.photo(Adjustments(strength=0, grain=0), before=True,
                                        preview=True, preview_limit=800)
                    self.camera_look = fit_camera(path, clean)
                look = self.camera_look
        original = size_for(frame.pixels.shape, 0)
        if crop is not None and lighting and lighting.vignette:
            lighting = replace(lighting, lens_frame=(*crop_size(*original, angle),
                                                       *crop_box(*original, angle, crop)))
        original_frame = frame
        if before and base == 'clean':
            repairs = ()
        frame, sources = self.repair_frame(frame, repairs)
        frame = self.straighten(frame, angle, crop)
        native = size_for(frame.pixels.shape, 0)
        framed = settings.film_border != 'off' and not before
        if framed:
            target = film_layout(*native, settings, stock if base == 'film' else None, edge, preset)
        else:
            target = plan(preset, *native) if preset else None
        if target:
            edge = target.edge
        content = size_for(frame.pixels.shape, edge)
        width, height = (target.width, target.height) if target else content
        def output_finish(pixels):
            if intent == 'master' or not amount:
                return pixels
            from output_finish import finish
            return finish(pixels, intent, amount, inches, distance, max(width, height))

        if export:
            fmt = data.get('format', 'tiff')
            if fmt not in ('tiff', 'jpeg'):
                raise ValueError('Select TIFF or JPEG.')
            quality = number(data, 'quality', 95, 75, 100, True)
            photo = self.gpu.photo(frame, settings, edge, tiff=fmt == 'tiff',
                                   camera_look=look, lighting=lighting, lens=lens)
            photo = output_finish(photo)
            if target:
                photo = target.apply(photo)
            ppi = max(1, round(max(width, height)/inches)) if intent in ('matte', 'glossy') else 300
            if render_proof:
                # Never consult the destination, create files or register an export.
                stream = io.BytesIO()
                if fmt == 'jpeg':
                    jpeg(photo, stream, quality, ppi)
                    mime = 'image/jpeg'
                else:
                    from PIL import Image
                    from imaging import SRGB
                    Image.fromarray(display_rgb(photo)).save(stream, format='PNG', compress_level=1,
                                                             icc_profile=SRGB.tobytes())
                    mime = 'image/png'
                return stream.getvalue(), mime, {'X-Output': f'{width} x {height}'}
            mark = ir_filter if stock == 'ir590aero' and frame.ir.xe1 else None
            copy = self.sessions.copies.get(data['id'], 0)
            stem = f'{path.stem}-copy-{copy}' if copy else path.stem
            try:
                dest = save_photo(
                    photo, out, stem, fmt, quality, STOCKS[stock],
                    settings.strength, settings.variation, mark,
                    create_directory=self.destination.folder is None,
                    layered=(emulsion != 'classic' and settings.strength > 0 and settings.grain > 0),
                    film_scale=settings.film_scale, interlayer=settings.interlayer,
                    color=settings, camera=look is not None, preset=preset, intent=intent, ppi=ppi,
                    scan=settings if settings.scan_enabled and settings.scan_amount else None)
            except OSError as error:
                raise DestinationError(f'Cannot save to {out}. {error}') from error
            print(f'Saved {dest}', flush=True)
            result = dict(path=str(dest), width=width, height=height)
            if sys.platform == 'win32':
                key = secrets.token_hex(8)
                self.exports[key] = dest.parent
                result['folder'] = key
            return result
        detail = None
        if data.get('view') == 'detail':
            detail = (number(data, 'x', .5, 0, 1), number(data, 'y', .5, 0, 1),
                      number(data, 'detailWidth', 960, 1, 1600, True),
                      number(data, 'detailHeight', 640, 1, 1200, True))
        limit = {'thumb': 320, 'fast': 800}.get(data.get('view'), 1600)
        preview = dict(preview=True, detail=detail, before=before, preview_limit=limit,
                       camera_look=look, lighting=lighting, lens=lens, proof_tiff=data.get('format') == 'tiff')
        thumb = data.get('view') == 'thumb'
        inspect = not before and not thumb
        group = data.get('difference') if inspect else None
        mask = (number(data, 'show_band', None, 0, 7, True)
                if inspect and 'show_band' in data else None)
        picking = inspect and data.get('pick_color') is True
        proof = ColorPreview(picking or mask is not None, inspect and data.get('check_highs') is True)
        proof.check_lows = inspect and data.get('check_lows') is True
        if inspect and ('show_mask' in data or group == 'mask'):
            key = 'diff_mask' if group == 'mask' else 'show_mask'
            index = number(data, key, None, 0, len(data.get('masks', [])) - 1, True)
            if key == 'show_mask':
                proof.mask_index = index
        if inspect and 'show_brush' in data:
            # Negative indices address brush layers, positive and zero address masks.
            proof.mask_index = -1 - number(data, 'show_brush', None, 0, len(data.get('brush', []))-1, True)
        photo = frame.photo(settings, edge, color_preview=proof, **preview)
        headers = {}
        if inspect and settings.strength and data.get('lab_meter') is True and settings.lab_mode == 'auto':
            headers['X-Lab-Lock'] = json.dumps(frame.lab_meter(settings))
        if inspect and settings.strength and data.get('density_graph') is True:
            headers['X-Film-Density'] = json.dumps(density_graph(settings), separators=(',', ':'))
        if not thumb and not data.get('trial'):
            self.color_sample = None
        if picking:
            token = secrets.token_hex(12)
            self.color_sample = token, proof.samples
            headers['X-Color-Sample'] = token
        for name, flags in [('X-Highs', proof.clipped), ('X-Lows', proof.shadows)]:
            if flags is not None:
                counts = np.count_nonzero(flags, axis=(0, 1))
                total = int(np.count_nonzero(flags.any(axis=2)))
                headers[name] = json.dumps([*map(int, counts), total, int(photo.shape[0]*photo.shape[1])])
        if group is not None:
            # Subtract before JPEG compression, at identical crop and grain
            # coordinates. Only this explicit preview needs the second render.
            if group == 'mask':
                ref = replace(lighting, masks=lighting.masks[:index] + lighting.masks[index+1:])
                reference = frame.photo(settings, edge, **dict(preview, lighting=ref))
            elif group == 'brush':
                ref = replace(lighting, brush=()) if lighting else None
                reference = frame.photo(settings, edge, **dict(preview, lighting=ref))
            elif group == 'studio':
                ref = replace(lighting, studio=None) if lighting else None
                reference = frame.photo(settings, edge, **dict(preview, lighting=ref))
            elif group == 'repairs':
                baseline = self.straighten(original_frame, angle, crop)
                reference = baseline.photo(settings, edge, **preview)
            elif group == 'lens':
                ref = replace(lighting, vignette=0.) if lighting else None
                reference = frame.photo(settings, edge, **dict(preview, lighting=ref, lens=None))
            else:
                reference = frame.photo(without_group(settings, group), edge, **preview)
            delta = np.subtract(photo, reference, dtype=np.int16)
            np.abs(delta, out=delta)
            photo = np.minimum(delta * 6, 255).astype(np.uint8)
        elif inspect and data.get('dust_view') is True:
            # Suppress broad gradients and fine grain in the diagnostic.
            from scipy.ndimage import gaussian_filter
            gray = photo.astype('f').mean(axis=2)
            smooth = gaussian_filter(gray, 1.15)
            dark = gaussian_filter(gray, 9.) - smooth
            mono = np.clip(28 + dark * 15, 0, 255).astype('uint8')
            photo = np.repeat(mono[..., None], 3, axis=2)
        elif proof.mask is not None:
            # A translucent ruby overlay keeps the underlying photo visible.
            opacity = proof.mask[..., None] * .58
            photo = np.rint(photo * (1. - opacity) + opacity * np.array([255, 35, 80], 'f')).astype('uint8')
        elif mask is not None:
            from color_grade import band_mask
            # Unaffected colors go dark. White means full influence.
            weights = band_mask(proof.samples, mask)
            photo = np.repeat(np.rint(255 * weights).astype(np.uint8)[..., None], 3, axis=2)
        elif ((proof.clipped is not None and data.get('show_highs') is True)
              or (proof.shadows is not None and data.get('show_lows') is True)):
            flags = proof.shadows if data.get('show_lows') is True and proof.shadows is not None else proof.clipped
            active = flags.any(axis=2)
            photo = np.repeat((photo.mean(axis=2) * .35).astype(np.uint8)[..., None], 3, axis=2)
            photo[active] = flags[active] * 255
        if inspect and data.get('output_preview') is True and group is None:
            photo = output_finish(photo)
        ph, pw = photo.shape[:2]
        if not thumb:
            rect = (0, 0, *content)
            if detail:
                x0 = min(content[0]-pw, max(0, round(detail[0]*content[0] - pw/2)))
                y0 = min(content[1]-ph, max(0, round(detail[1]*content[1] - ph/2)))
                rect = (x0, y0, pw, ph)
            headers['X-Detail-Rect'] = ' '.join(map(str, rect))
            headers['X-Repair-Sources'] = json.dumps(sources, separators=(',', ':'))
        if pixels_only:
            return photo
        if comparison is not None:
            if (not isinstance(comparison, dict) or data.get('id') != self.current or
                    comparison.get('id') != self.current or comparison.get('view') != 'fit' or
                    data.get('view') != 'fit'):
                raise ValueError('Compare two Fit previews of the open photo.')
            ref = self.process(comparison, False, pixels_only=True)
            if photo.shape != ref.shape:
                raise ValueError('The comparison framing changed.')
            diff = np.abs(np.subtract(photo, ref, dtype=np.int16))
            photo = np.minimum(diff * 6, 255).astype('uint8')
        if (target and not detail and not thumb and not data.get('content_only')
                and not (framed and group is not None)):
            photo = target.preview(photo)
        px, py = (photo.shape[1]-pw)//2, (photo.shape[0]-ph)//2
        output = io.BytesIO()
        jpeg(photo, output, 99 if detail else 95)
        return output.getvalue(), {
            **headers,
            'X-IR-Note': frame.ir.balance(frame.pixels, settings.ir_point)[1] if ir else '',
            'X-Camera': re.sub('[^ -~]', '', frame.camera),
            'X-As-Shot': str(frame.balance.kelvin), 'X-Raw': str(int(frame.is_raw)),
            'X-Size': f'{original[0]} x {original[1]}', 'X-ISO': str(frame.iso),
            'X-Content': f'{content[0]} x {content[1]}',
            'X-Photo-Rect': f'{px} {py} {pw} {ph}',
            'X-Print-Curve': preview_curve(settings),
            'X-Output': f'{width} x {height}', 'X-Exposure': f'{frame.meter:.3f}'}


def manual_document():
    """Bundle fixed illustrations on demand so help works after the editor closes."""
    def embed(match):
        image = ROOT / 'manual-images' / match[1].decode('ascii')
        return b'src="data:image/jpeg;base64,' + base64.b64encode(image.read_bytes()) + b'"'
    return re.sub(rb'src="manual-images/([a-z0-9-]+[.]jpg)"', embed,
                  (ROOT / 'manual.html').read_bytes())


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Keep session URLs out of console logs.

    def send(self, body, mime='application/json', headers=None, status=200):
        if mime == 'application/json':
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' blob: data:; "
                         "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        return (self.headers.get('Host') == self.server.host and self.path.startswith(self.server.prefix)
                and self.headers.get('Origin', self.server.origin) == self.server.origin)

    def do_GET(self):
        if self.allowed() and self.path == self.server.prefix:
            self.send((ROOT / 'index.html').read_bytes(), 'text/html; charset=utf-8')
        elif self.allowed() and self.path == self.server.prefix + 'manual.html':
            self.send(manual_document(), 'text/html; charset=utf-8')
        elif self.allowed() and self.path[len(self.server.prefix):] in (
                'codex_link.js', 'codex_panel.js', 'codex_panel.css',
                'brush.css', 'brush.js', 'studio.css', 'studio.js', 'film_effects.css', 'film_effects.js',
                'gpu_settings.css', 'gpu_settings.js', 'viewing.js', 'viewing.css', 'editor_api.css',
                'sessions.js', 'sessions.css', 'repairs.js', 'repairs.css', 'editor_api.js',
                'film_library.css', 'film_library.js', 'calibrate_scan.css', 'calibrate_scan.js',
                'darkroom.css', 'darkroom.js', 'color_tools.js', 'color_tools.css',
                'lens_tools.js', 'lens_tools.css', 'edit_history.js', 'curve_editor.js', 'curve_editor.css',
                'browser.css', 'browser.js', 'transfer.css', 'transfer.js', 'export_set.js',
                'straighten.css', 'straighten.js', 'subject.js', 'subject.css'):
            asset = ROOT / self.path[len(self.server.prefix):]
            self.send(asset.read_bytes(), 'text/css' if asset.suffix == '.css' else 'text/javascript')
        elif self.allowed() and self.path == self.server.prefix + 'state':
            with self.server.photos.lock:
                self.send(self.server.photos.state(initial=True))
        else:
            self.send({'error': 'Unknown page'}, status=404)

    def upload(self, length):
        filename = unquote(self.headers.get('X-Filename', ''))
        if not 0 < length <= 600 * 1024**2:
            raise ValueError('Use Open photo for files over 600 MB.')
        if (Path(filename).suffix.lower() not in FORMATS or re.search(r'[\\/:*?"<>|\x00-\x1f]', filename)
                or Path(filename).is_reserved()):
            raise ValueError('Drop a RAW, TIFF, JPEG or PNG file with a Windows-compatible name.')
        target = Path(tempfile.mkdtemp(dir=self.server.photos.scratch)) / filename
        with target.open('xb') as file:
            while length:
                chunk = self.rfile.read(min(length, 1024**2))
                if not chunk:
                    raise ValueError('The photo transfer was interrupted.')
                file.write(chunk)
                length -= len(chunk)
        self.server.photos.add([target])

    def do_POST(self):
        if not self.allowed():
            self.send({'error': 'Open the current Digital Film window.'}, status=403)
            return
        try:
            action = self.path[len(self.server.prefix):]
            # The broker waits for the foreground page. It must never own
            # the renderer lock needed to answer a tool request.
            if action.startswith('chatgpt-'):
                # Native requests belong to this page. MCP never receives an account operation.
                if self.headers.get('Origin') != self.server.origin or self.headers.get_content_type() != 'application/json':
                    self.send({'error': 'Use the active editor window.'}, status=403)
                    return
                self.send(self.server.chat.handle(action[8:], self.read_json()))
                return
            if action == 'codex-setup':
                self.send(codex_setup())
                return
            if action in ('codex-start', 'codex-stop', 'codex-poll', 'codex-reply', 'codex-rpc'):
                self.send(self.server.bridge.handle(action, self.read_json(), self.headers))
                return
            if action == 'reference':
                length = int(self.headers.get('Content-Length', 0))
                if not 0 < length <= MAX_REFERENCE_BYTES:
                    raise ValueError('Choose a reference up to 512 MiB.')
                suffix = Path(unquote(self.headers.get('X-Filename', ''))).suffix
                with self.server.preview_slots:
                    image = reference_preview(self.rfile.read(length), suffix)
                self.send(image, 'image/jpeg', {'X-Scene': json.dumps(describe_preview(image))})
                return
            if self.path == self.server.prefix + 'browse-image':
                # Thumbnails and embedded previews need no decoded editor
                # frame. Slow decodes must not block flipping through a folder.
                data = self.read_json()
                with self.server.preview_slots:
                    path = self.server.photos.browse_path(data.get('id'))
                    body, source = browse_preview(path, data.get('thumb') is True)
                self.send(body, 'image/jpeg', {'X-Source': source})
                return
            with self.server.photos.lock:
                self.dispatch()
        except (ConnectionResetError, BrokenPipeError):
            pass
        except DestinationError as error:
            self.send({'error': str(error), 'destinationError': True}, status=400)
        except Exception as error:
            message = str(error) or type(error).__name__
            print('Digital Film:', message, flush=True)
            self.send({'error': message}, status=400)

    def read_json(self):
        length = int(self.headers.get('Content-Length', 0))
        action = self.path[len(self.server.prefix):]
        limit = {'session-save': 20*1024**2, 'codex-reply': 16*1024**2, 'chatgpt-next': 24*1024**2,
                 'codex-render': 2*1024**2}.get(action, 640*1024)
        if not 0 <= length <= limit:
            raise ValueError('Invalid request size.')
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise ValueError('Invalid request.')
        return data

    def dispatch(self):
        photos = self.server.photos
        action = self.path[len(self.server.prefix):]
        length = int(self.headers.get('Content-Length', 0))
        if action == 'upload':
            self.upload(length)
            self.send(photos.state())
            return
        data = self.read_json()
        if action == 'gpu':
            self.send(photos.gpu.handle(data))
            return
        if action == 'export-folder':
            if data.get('default') is True:
                photos.destination.change(None)
            else:
                chosen = self.server.export_chooser(initial=available_folder(photos.destination.folder))
                if chosen:
                    photos.destination.change(chosen)
            self.send(photos.destination.info())
            return
        if action == 'film-library':
            self.send(photos.films.handle(data))
            return
        if action.startswith(('session-', 'virtual-')):
            self.send(photos.sessions.handle(action, data))
        elif action == 'map-dust':
            self.send(photos.transfer_dust(data))
        elif action == 'browse-folder':
            folder = self.server.folder_chooser(initial=photos.source.initial())
            self.send(photos.open_folder(folder) if folder else None)
        elif action == 'browse-inspect':
            image, headers = photos.inspect(data)
            self.send(image, 'image/jpeg', headers)
        elif action == 'browse-add':
            self.send(photos.add_targets(data.get('ids')))
        elif action == 'browse-edit':
            photos.edit_browsed(data.get('id'))
            self.send(photos.state())
        elif action == 'open':
            paths = self.server.chooser(initial=photos.source.initial())
            if paths:
                if not photos.add(paths):
                    raise ValueError('Select a RAW, TIFF, JPEG or PNG.')
                photos.source.remember(photos.items[photos.current].parent)
            self.send(photos.state())
        elif action == 'select' and data.get('id') in photos.items:
            photos.current = data['id']
            self.send(photos.state())
        elif action == 'pick-color':
            self.send(photos.pick_color(data))
        elif action == 'codex-render':
            if data.get('id') != photos.current or data.get('view') not in ('fast','fit','detail'):
                raise ValueError('Choose the current photo and a preview size.')
            comparison = data.pop('comparison', None)
            for options in [data] + ([comparison] if isinstance(comparison, dict) else []):
                options.update(trial=True, content_only=True, before=False, check_highs=True, check_lows=True)
            image, headers = photos.process(data, False, comparison=comparison)
            headers['X-Scene'] = json.dumps(describe_preview(image), separators=(',', ':'))
            self.send(image, 'image/jpeg', headers)
        elif action == 'preview':
            image, headers = photos.process(data, False)
            self.send(image, 'image/jpeg', headers)
        elif action == 'proof':
            self.send(*photos.process(data, True, render_proof=True))
        elif action == 'export':
            self.send(photos.process(data, True))
        elif action == 'folder' and data.get('id') in photos.exports:
            os.startfile(photos.exports[data['id']])
            self.send({})
        else:
            self.send({'error': 'Unknown action.'}, status=404)


@contextmanager
def server_context(paths, handler=Handler, *, chooser=choose_files, folder_chooser=choose_folder,
                   drop_folder=None, preference=None, export_chooser=None):
    with tempfile.TemporaryDirectory(prefix='DigitalFilm-') as temp:
        with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
            server.photos = Library(paths, Path(temp), drop_folder, preference or preference_path())
            server.export_chooser = export_chooser or (lambda *, initial=None: choose_folder(export=True, initial=initial))
            server.chooser = chooser
            server.folder_chooser = folder_chooser
            server.preview_slots = threading.BoundedSemaphore(2)
            server.host = f'127.0.0.1:{server.server_port}'
            server.origin = 'http://' + server.host
            server.prefix = '/' + secrets.token_urlsafe(24) + '/'
            server.chat = ChatEditor((preference or preference_path()).parent)
            server.bridge = Bridge(server.host, server.prefix, (preference or preference_path()).parent)
            try:
                yield server
            finally:
                server.bridge.close()
                server.chat.close()


def serve(paths, browser=True):
    with server_context(paths) as server:
        url = server.origin + server.prefix
        print('Digital Film is running on this computer. Press Ctrl+C here to exit.', flush=True)
        print(url, flush=True)
        if browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    if len(sys.argv) in (2, 3) and sys.argv[1] in ('--choose', '--choose-folder', '--export-folder'):
        flag = sys.argv[1]
        choose(folder=flag != '--choose', export=flag == '--export-folder',
               initial=Path(sys.argv[2]) if len(sys.argv) == 3 else None)
    elif os.environ.get('DIGITAL_FILM_COMPARE_590') == '1':
        from ir_sheet import run
        sys.exit(run(sys.argv[1:], Library))
    else:
        serve(sys.argv[1:])
