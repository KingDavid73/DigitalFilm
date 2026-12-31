"""Local desktop entry point. Only selections made in the app are accessible."""
import io
import json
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote
import webbrowser

# Avoid oversubscription for small 3x3 matrix multiplies and 51 MP demosaicing.
os.environ.setdefault('OMP_NUM_THREADS', '6')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')

from imaging import FORMATS, Frame, jpeg, save_photo, size_for
from development import DEVELOPMENT
from portra import Adjustments, FILM_WIDTH_UM
from stocks import STOCKS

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


def choose():
    import tkinter as tk
    from tkinter import filedialog
    window = tk.Tk()
    window.withdraw()
    window.attributes('-topmost', True)
    names = filedialog.askopenfilenames(
        parent=window, title="Open photos in Digital Film",
        initialdir=str(next((p for p in sample_folders() if p.is_dir()), ROOT.parent)),
        filetypes=[('Photographs', '*.raf *.RAF *.tif *.tiff *.png *.jpg *.jpeg'),
                   ('All files', '*.*')])
    print(json.dumps(list(names)))
    window.destroy()


def choose_files():
    # Keep the development launcher's Tk dialog on its own main thread.
    dialog = subprocess.run([sys.executable, str(ROOT / 'app.py'), '--choose'],
                            capture_output=True)
    if dialog.returncode:
        raise ValueError('Could not open the system file chooser. Drop a photo in the window.')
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


class Library:
    def __init__(self, paths, scratch, drop_folder=None):
        self.items = {}
        self.ir_defaults = {}
        self.current = None
        self.scratch = scratch
        self.drop_folder = drop_folder or (ROOT / 'Developed')
        self.exports = {}
        self.loaded = None
        self.frame = None
        self.lock = threading.Lock()
        self.add(paths)
        if not self.items:
            for folder in sample_folders():
                try:
                    paths = sorted(folder.iterdir(), key=lambda f: (f.suffix.lower() != '.raf', f.name.lower()))
                except OSError:
                    continue
                self.add(paths)
                if self.items:
                    self.current = next((k for k, ir in self.ir_defaults.items() if ir), self.current)
                    break

    def add(self, paths):
        first = None
        for path in paths:
            path = Path(path).resolve()
            if not path.is_file() or path.suffix.lower() not in FORMATS:
                continue
            key = next((k for k, item in self.items.items() if item == path), None)
            if key is None:
                key = secrets.token_hex(8)
                self.items[key] = path
            self.ir_defaults[key] = xe1_default(path)
            first = first or key
        if first:
            self.current = first
        return first

    def state(self):
        return dict(version=VERSION, files=[dict(id=k, name=p.name, raw=p.suffix.lower() == '.raf',
                                irDefault=self.ir_defaults[k])
                           for k, p in self.items.items()],
                    current=self.current, stocks=[s.metadata(k) for k, s in STOCKS.items()])

    def get_photo(self, key, infrared=False):
        if key not in self.items:
            raise ValueError('Reopen the photo to start a new session.')
        path = self.items[key]
        stamp = (key, path.stat().st_mtime_ns, path.stat().st_size, infrared)
        if stamp != self.loaded:
            self.frame = None
            self.loaded = None
            self.frame = Frame.open(path, infrared=infrared)
            self.loaded = stamp
        return path, self.frame

    def process(self, data, export):
        stock = data.get('stock', 'portra400')
        if stock not in STOCKS:
            raise ValueError('Select an available film stock.')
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
        settings = Adjustments(
            development=development,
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
        path, frame = self.get_photo(data.get('id'), infrared=ir)
        width, height = size_for(frame.pixels.shape, edge)
        if export:
            fmt = data.get('format', 'tiff')
            if fmt not in ('tiff', 'jpeg'):
                raise ValueError('Select TIFF or JPEG.')
            quality = number(data, 'quality', 95, 75, 100, True)
            out = self.drop_folder if self.scratch in path.parents else path.parent / 'Developed'
            photo = frame.photo(settings, edge, tiff=fmt == 'tiff')
            mark = ir_filter if stock == 'ir590aero' and frame.ir.xe1 else None
            dest = save_photo(photo, out, path.stem, fmt, quality,
                              STOCKS[stock], settings.strength, settings.variation, mark,
                              layered=(emulsion != 'classic' and settings.strength > 0
                                       and settings.grain > 0),
                              film_scale=settings.film_scale, interlayer=settings.interlayer,
                              color=settings,
                              scan=settings if settings.scan_enabled and settings.scan_amount else None)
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
        photo = frame.photo(settings, edge, preview=True, detail=detail,
                            before=data.get('before') is True, preview_limit=limit)
        output = io.BytesIO()
        jpeg(photo, output, 99 if detail else 95)
        original = size_for(frame.pixels.shape, 0)
        return output.getvalue(), {
            'X-IR-Note': frame.ir.balance(frame.pixels, settings.ir_point)[1] if ir else '',
            'X-Camera': re.sub('[^ -~]', '', frame.camera),
            'X-As-Shot': str(frame.balance.kelvin), 'X-Raw': str(int(frame.is_raw)),
            'X-Size': f'{original[0]} x {original[1]}', 'X-ISO': str(frame.iso),
            'X-Output': f'{width} x {height}', 'X-Exposure': f'{frame.meter:.3f}'}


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
        elif self.allowed() and self.path == self.server.prefix + 'state':
            with self.server.photos.lock:
                self.send(self.server.photos.state())
        else:
            self.send({'error': 'Unknown page'}, status=404)

    def upload(self, length):
        filename = unquote(self.headers.get('X-Filename', ''))
        if not 0 < length <= 600 * 1024**2:
            raise ValueError('Use Open photo for files over 600 MB.')
        if (Path(filename).suffix.lower() not in FORMATS or re.search(r'[\\/:*?"<>|\x00-\x1f]', filename)
                or Path(filename).is_reserved()):
            raise ValueError('Drop a RAF, TIFF, JPEG or PNG file with a Windows-compatible name.')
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
            with self.server.photos.lock:
                self.dispatch()
        except (ConnectionResetError, BrokenPipeError):
            pass
        except Exception as error:
            message = str(error) or type(error).__name__
            print('Digital Film:', message, flush=True)
            self.send({'error': message}, status=400)

    def dispatch(self):
        photos = self.server.photos
        action = self.path[len(self.server.prefix):]
        length = int(self.headers.get('Content-Length', 0))
        if action == 'upload':
            self.upload(length)
            self.send(photos.state())
            return
        if not 0 <= length <= 8192:
            raise ValueError('Invalid request size.')
        data = json.loads(self.rfile.read(length))
        if action == 'open':
            paths = self.server.chooser()
            if paths and not photos.add(paths):
                raise ValueError('Select a RAF, TIFF, JPEG or PNG.')
            self.send(photos.state())
        elif action == 'select' and data.get('id') in photos.items:
            photos.current = data['id']
            self.send(photos.state())
        elif action == 'preview':
            image, headers = photos.process(data, False)
            self.send(image, 'image/jpeg', headers)
        elif action == 'export':
            self.send(photos.process(data, True))
        elif action == 'folder' and data.get('id') in photos.exports:
            os.startfile(photos.exports[data['id']])
            self.send({})
        else:
            self.send({'error': 'Unknown action.'}, status=404)


@contextmanager
def server_context(paths, handler=Handler, *, chooser=choose_files, drop_folder=None):
    with tempfile.TemporaryDirectory(prefix='DigitalFilm-') as temp:
        with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
            server.photos = Library(paths, Path(temp), drop_folder)
            server.chooser = chooser
            server.host = f'127.0.0.1:{server.server_port}'
            server.origin = 'http://' + server.host
            server.prefix = '/' + secrets.token_urlsafe(24) + '/'
            yield server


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
    if sys.argv[1:] == ['--choose']:
        choose()
    elif os.environ.get('DIGITAL_FILM_COMPARE_590') == '1':
        from ir_sheet import run
        sys.exit(run(sys.argv[1:], Library))
    else:
        serve(sys.argv[1:])
