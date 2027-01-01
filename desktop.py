"""Digital Film desktop launcher for the self-contained Windows build."""

import ctypes
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser

# The embedded interpreter intentionally ignores the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))


from identity import DISPLAY_NAME
from raw_formats import PHOTO_FILTER


def pictures():
    if sys.platform == 'win32':
        # FOLDERID_Pictures follows a relocated Pictures folder, including OneDrive.
        from uuid import UUID
        folder = UUID('33E28130-4E1E-4676-835A-98395C3BC3BB').bytes_le
        value = ctypes.c_wchar_p()
        shell = ctypes.windll.shell32
        if shell.SHGetKnownFolderPath(folder, 0, None, ctypes.byref(value)) == 0:
            try:
                return Path(value.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(value)
    return Path.home() / 'Pictures'


def selected_paths(text):
    """Decode the Windows dialog's single path or folder plus N names."""
    paths = text.partition('\0\0')[0].split('\0')
    if len(paths) == 1:
        return paths if paths[0] else []
    return [Path(paths[0]) / name for name in paths[1:]]


def _dialog_owner():
    """Parent native dialogs to the active editor, if it still has focus."""
    from ctypes import wintypes as w
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = w.HWND
    owner = user.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(512)
    user.GetWindowTextW(w.HWND(owner), title, len(title))
    return owner if DISPLAY_NAME in title.value else None


def choose_windows(*, initial=None):
    """Unicode, multi-select Windows dialog. The embedded Python has no Tk."""
    from ctypes import wintypes as w

    class OpenFileName(ctypes.Structure):
        _fields_ = [
            ('lStructSize', w.DWORD), ('hwndOwner', w.HWND), ('hInstance', w.HINSTANCE),
            ('lpstrFilter', w.LPCWSTR), ('lpstrCustomFilter', w.LPWSTR),
            ('nMaxCustFilter', w.DWORD), ('nFilterIndex', w.DWORD),
            ('lpstrFile', w.LPWSTR), ('nMaxFile', w.DWORD),
            ('lpstrFileTitle', w.LPWSTR), ('nMaxFileTitle', w.DWORD),
            ('lpstrInitialDir', w.LPCWSTR), ('lpstrTitle', w.LPCWSTR), ('Flags', w.DWORD),
            ('nFileOffset', w.WORD), ('nFileExtension', w.WORD), ('lpstrDefExt', w.LPCWSTR),
            ('lCustData', w.LPARAM), ('lpfnHook', w.LPVOID), ('lpTemplateName', w.LPCWSTR),
            ('pvReserved', w.LPVOID), ('dwReserved', w.DWORD), ('FlagsEx', w.DWORD)
        ]

    names = ctypes.create_unicode_buffer(65536)
    dialog = OpenFileName()
    dialog.lStructSize = ctypes.sizeof(dialog)
    dialog.hwndOwner = _dialog_owner()
    dialog.lpstrTitle = 'Open photos in ' + DISPLAY_NAME
    dialog.lpstrFilter = 'Photographs\0' + ';'.join(PHOTO_FILTER) + '\0All files\0*.*\0\0'
    dialog.nFilterIndex = 1
    dialog.lpstrFile = ctypes.cast(names, w.LPWSTR)
    dialog.nMaxFile = len(names)
    dialog.lpstrInitialDir = str(initial or pictures())
    # Explorer, multi-select, require files and folders, hide read-only,
    # keep the working directory and leave selections out of Recent Items.
    dialog.Flags = 0x80000 | 0x200 | 0x1000 | 0x800 | 0x4 | 0x8 | 0x2000000
    comdlg = ctypes.windll.comdlg32
    if comdlg.GetOpenFileNameW(ctypes.byref(dialog)):
        return selected_paths(names[:])
    code = comdlg.CommDlgExtendedError()
    if code == 0x3003:
        raise ValueError('Select fewer photos at a time.')
    if code:
        raise OSError(f'Windows could not open the file picker (0x{code:X}). Drop a photo instead.')
    return []


def _shell_call(interface, slot, *args):
    """Invoke a ShObjIdl_core.h vtable entry with explicitly typed arguments."""
    ptr = ctypes.c_void_p
    table = ctypes.cast(interface, ctypes.POINTER(ctypes.POINTER(ptr)))[0]
    prototype = ctypes.WINFUNCTYPE(ctypes.c_int32, ptr, *map(type, args))
    return prototype(table[slot])(interface, *args)


def choose_folder_windows(title='Browse photos in ' + DISPLAY_NAME, *, initial=None):
    """Use the Explorer folder picker on this request's own COM thread."""
    from uuid import UUID

    def check(hr):
        if hr < 0:
            raise OSError(f'Windows folder picker failed (0x{hr & 0xffffffff:08X}).')

    clsid = UUID('DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7').bytes_le  # FileOpenDialog
    iid = UUID('D57C7288-D4AD-4768-BE02-9D969532D960').bytes_le  # IFileOpenDialog
    dialog = ctypes.c_void_p()
    item = ctypes.c_void_p()
    start = ctypes.c_void_p()
    path = ctypes.c_wchar_p()
    ole = ctypes.windll.ole32
    check(ole.CoInitializeEx(None, 2 | 4))  # apartment threaded, disable OLE 1 DDE
    try:
        check(ole.CoCreateInstance(clsid, None, 1, iid, ctypes.byref(dialog)))
        flags = ctypes.c_uint32()
        check(_shell_call(dialog, 10, ctypes.pointer(flags)))  # GetOptions
        # Preserve the current directory, choose one existing filesystem
        # folder, leave shortcuts unresolved and skip Recent Items.
        flags.value |= 0x8 | 0x20 | 0x40 | 0x800 | 0x100000 | 0x2000000
        check(_shell_call(dialog, 9, flags))  # SetOptions
        check(_shell_call(dialog, 17, ctypes.c_wchar_p(title)))  # SetTitle
        # Windows remembers the last location of FileOpenDialog globally.
        # SetFolder (not SetDefaultFolder) makes the explicit starting folder win.
        # Give each use its own shell history as well.
        client = UUID('7e9e5c0b-cf4b-415e-b0ef-9a21d30b4d32' if title == 'Choose export folder'
                      else 'ac002196-dcaf-4bb0-97ca-0fe850d601dd').bytes_le
        guid = (ctypes.c_ubyte * 16).from_buffer_copy(client)
        check(_shell_call(dialog, 24, ctypes.pointer(guid)))  # SetClientGuid
        start_path = initial if initial else pictures()
        if not start_path.is_dir():
            start_path = Path.home()
        shell = ctypes.windll.shell32
        shell.SHCreateItemFromParsingName.restype = ctypes.c_int32
        shell_iid = (ctypes.c_ubyte * 16).from_buffer_copy(UUID('43826d1e-e718-42ee-bc55-a1e261c37bfe').bytes_le)
        hr = shell.SHCreateItemFromParsingName(ctypes.c_wchar_p(str(start_path)), None,
                                               ctypes.byref(shell_iid), ctypes.byref(start))
        if hr >= 0 and start:
            check(_shell_call(dialog, 12, start))  # SetFolder
        result = _shell_call(dialog, 3, ctypes.c_void_p(_dialog_owner()))  # Show
        if result & 0xffffffff == 0x800704C7:  # HRESULT_FROM_WIN32(ERROR_CANCELLED)
            return None
        check(result)
        check(_shell_call(dialog, 20, ctypes.pointer(item)))  # GetResult
        # IShellItem.GetDisplayName(SIGDN_FILESYSPATH)
        check(_shell_call(item, 5, ctypes.c_uint32(0x80058000), ctypes.pointer(path)))
        return Path(path.value)
    finally:
        if path:
            ole.CoTaskMemFree(path)
        if start:
            _shell_call(start, 2)
        if item:
            _shell_call(item, 2)  # Release
        if dialog:
            _shell_call(dialog, 2)
        ole.CoUninitialize()


def browsers():
    import winreg
    for name, product, exe in [('Chrome', 'Google/Chrome', 'chrome.exe'),
                               ('Edge', 'Microsoft/Edge', 'msedge.exe')]:
        key = 'Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\' + exe
        candidates = []
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, key) as app:
                    candidates.append(Path(os.path.expandvars(winreg.QueryValue(app, '').strip('"'))))
            except OSError:
                pass
        for root in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
            if os.environ.get(root):
                candidates.append(Path(os.environ[root]) / product / 'Application' / exe)
        for path in candidates:
            if path.is_absolute() and path.name.lower() == exe and path.is_file():
                yield name, path
                break


def launch(url):
    """Keep the editor in a separate browser profile from regular browsing."""
    if sys.platform == 'win32':
        root = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local'))
        for name, exe in browsers():
            profile = root / 'Digital Film' / 'Browser' / name
            try:
                profile.mkdir(parents=True, exist_ok=True)
                subprocess.Popen([str(exe), '--app=' + url, '--user-data-dir=' + str(profile),
                                  '--no-first-run', '--no-default-browser-check',
                                  '--disable-background-mode', '--start-maximized'])
                return
            except OSError:
                continue
    if not webbrowser.open(url):
        raise RuntimeError('Could not open a browser. Install Chrome or Edge and try again.')


def run_session(app, paths, opener=launch):
    """Keep the server alive while windows exist or an export is running."""
    class WindowHandler(app.Handler):
        def do_GET(self):
            if not self.allowed() or self.path != self.server.prefix + 'window':
                return super().do_GET()
            with lock:
                self.server.windows += 1
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                # EventSource reconnects automatically. A stream avoids browser
                # timer suspension when the user minimizes a long editing session.
                while True:
                    self.wfile.write(b': open\n\n')
                    if select.select([self.connection], [], [], 15)[0]:
                        break
            except OSError:
                pass  # The window was closed.
            finally:
                with lock:
                    self.server.windows -= 1
                    self.server.until = time.monotonic() + 6  # permit reload / reconnect

    lock = threading.Lock()
    pick = choose_windows if sys.platform == 'win32' else app.choose_files
    pick_folder = choose_folder_windows if sys.platform == 'win32' else app.choose_folder
    drop = pictures() / 'Digital Film' / 'Developed'
    with app.server_context(paths, WindowHandler, chooser=pick, folder_chooser=pick_folder,
                            export_chooser=(lambda *, initial=None: choose_folder_windows('Choose export folder', initial=initial))
                            if sys.platform == 'win32' else None, drop_folder=drop) as server:
        server.timeout = .5
        server.windows = 0
        server.until = time.monotonic() + 90  # bound failed startup
        opener(server.origin + server.prefix + '#desktop')
        while True:
            server.handle_request()
            with lock:
                if (not server.windows and time.monotonic() >= server.until
                        and not server.photos.lock.locked()):
                    break


def self_test(app):
    """Exercise the installed renderer on a small synthetic image, without a GUI."""
    import rawpy
    import tifffile
    from PIL import Image
    import chatgpt_auth, intent_client
    if sys.platform == 'win32':
        # Load the bundled bindings and ICD loader without probing for devices.
        import pyopencl
    assets = ['manual.html', 'raw_formats.py', 'chatgpt_auth.py', 'intent_client.py', 'identity.py', 'film_mcp.py', 'codex_bridge.py', 'references.py', 'codex_link.js', 'codex_panel.js', 'codex_panel.css',
              'brush.py', 'brush.js', 'brush.css', 'film_effects.py', 'film_border.py', 'film_fog.py',
              'gpu_manager.py', 'gpu_engine.py', 'film_kernels.cl', 'gpu_settings.js', 'gpu_settings.css',
              'film_effects.js', 'film_effects.css', 'studio.js', 'studio.css', 'viewing.css', 'viewing.js', 'output_finish.py', 'editor_api.css',
              'sessions.py', 'sessions.js', 'sessions.css', 'repairs.py', 'repairs.js', 'repairs.css', 'editor_api.js',
              'lens_tools.js', 'lens_tools.css', 'edit_history.js', 'curve_editor.js', 'curve_editor.css',
              'color_tools.js', 'color_tools.css', 'darkroom.js', 'darkroom.css', 'index.html', 'browser.js', 'browser.css', 'straighten.js', 'straighten.css',
              'subject.js', 'subject.css', 'transfer.js', 'export_set.js', 'transfer.css', 'camera_look.py', 'straighten.py']
    if not rawpy.libraw_version or not all((app.ROOT / name).is_file() for name in assets):
        raise RuntimeError('Missing LibRaw or editor interface.')
    if b'User manual' not in app.manual_document():
        raise RuntimeError('The offline manual is incomplete.')
    with tempfile.TemporaryDirectory(prefix='DigitalFilm-Test-') as tmp:
        path = Path(tmp) / 'Test frame.png'
        Image.linear_gradient('L').convert('RGB').save(path)
        photos = app.Library([path], Path(tmp) / 'scratch')
        from film_border import frame_size
        for fmt in ('jpeg', 'tiff'):
            border = '35mm' if fmt == 'jpeg' else '120'
            result = photos.process({'id': photos.current, 'format': fmt, 'scan_enabled': True,
                                     'emulsion': 'auto', 'film_scale': '35mm', 'interlayer': True,
                                     'film_border': border, 'leak_style': 'amber', 'roll_side': 'right',
                                     'repairs': [dict(kind='heal', x=.4, y=.55, r=.025)],
                                     'intent': 'phone', 'amount': 2, 'studio': dict(amount=65),
                                     'vibrance': 25, 'crossover': 100, 'development': 'push',
                                     'vignette': .5, 'vignette_midpoint': 65, 'post_vignette': -.4,
                                     'defringe_purple': 40, 'glare': 15,
                                     'masks': [dict(type='radial', angle=35, ev=.25, clarity=20),
                                               dict(type='linear', low=42, ev=-.2, warmth=8)],
                                     'tone_curve': [[0, 0], [150, 162], [255, 255]],
                                     'contrast': 15, 'texture': 10, 'clarity': -8,
                                     'gradation': 32, 'microcontrast': 24,
                                     'halation': 'custom', 'bloom': 20, 'diffusion': 12,
                                     'print_shoulder': 45, 'print_fade': 10,
                                     'grade_amounts': [10, 0, 15], 'highlight_color': 80,
                                     'hsl': [[12, 0, 10]] + [[0, 0, 0]] * 7,
                                     'crop': dict(x=.125, y=0., w=.75, h=1., ratio='3:4'),
                                     'spectral': True}, True)
            dest = Path(result['path'])
            if '-35mm-Interlayer-ThreeSpeed-EI800-Push1-D65-Cross100' not in dest.name:
                raise RuntimeError('Missing development settings on export.')
            with Image.open(dest) as image:
                if image.size != frame_size(192, 256, border) or not image.info.get('icc_profile'):
                    raise RuntimeError('Invalid export dimensions or missing color profile.')
                image.load()
            if fmt == 'tiff' and tifffile.imread(dest).dtype.name != 'uint16':
                raise RuntimeError('Expected 16-bit TIFF.')
    print('Digital Film self-test passed.')


if __name__ == '__main__':
    testing = sys.argv[1:] == ['--self-test']
    try:
        import app
        if testing:
            self_test(app)
        else:
            run_session(app, sys.argv[1:])
    except Exception as error:
        if sys.platform == 'win32' and not testing:
            ctypes.windll.user32.MessageBoxW(None, str(error) or type(error).__name__, DISPLAY_NAME, 0x10)
        raise
