"""Build a self-contained Windows x64 setup with Python 3.12 and NSIS 3.11."""
from pathlib import Path, PureWindowsPath
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'packaging'
BUILD = ROOT / 'build'
CACHE = BUILD / 'cache'
DEST = BUILD / 'payload'
OUT = ROOT / 'dist'
VERSION = re.search(r'VERSION "([\d.]+)"', (PACK / 'version.nsh').read_text())[1]
MAKENSIS = os.environ.get('MAKENSIS') or shutil.which('makensis') or str(
    Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'NSIS' / 'makensis.exe')
DATA = {
    'python-3.12.10-embed-amd64.zip': ('https://www.python.org/ftp/python/3.12.10/',
                                       '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'),
    'LibRaw-0.22.0.tar.gz': ('https://www.libraw.org/data/',
                             '1071e6e8011593c366ffdadc3d3513f57c90202d526e133174945ec1dd53f2a1'),
}
WHEELS = {
    'cffi-2.1.1-cp312-cp312-win_amd64.whl': 'f53e442b08449d42821fa4a4fba000095af9f62742a500f978a9f557ec44339a',
    'cryptography-50.0.0-cp311-abi3-win_amd64.whl': 'bd1c592e4d5974f0d08d4888e432157adba757c66da0246918e43677fafa2d30',
    'pycparser-3.0-py3-none-any.whl': 'b727414169a36b7d524c1c3e31839a521725078d7b2ff038656844266160a992',
    'pyjwt-2.13.0-py3-none-any.whl': '66adcc2aff09b3f1bbd95fc1e1577df8ac8723c978552fd43304c8a290ac5728',
    'numpy-2.3.5-cp312-cp312-win_amd64.whl': '86945f2ee6d10cdfd67bcb4069c1662dd711f7e2a4343db5cecec06b87cf31aa',
    'pillow-12.0.0-cp312-cp312-win_amd64.whl': '9fe611163f6303d1619bbcb653540a4d60f9e55e622d60a3108be0d5b441017a',
    'rawpy-0.26.1-cp312-cp312-win_amd64.whl': '30551fbb279f214390b9d7aa2b4227256f71324bb8a82cbe8dc4c8157835f834',
    'scipy-1.16.3-cp312-cp312-win_amd64.whl': '56edc65510d1331dae01ef9b658d428e33ed48b4f77b1d51caf479a0253f96dc',
    'tifffile-2025.10.16-py3-none-any.whl': '41463d979c1c262b0a5cdef2a7f95f0388a072ad82d899458b154a48609d759c',
    'pyopencl-2026.1.5-cp312-cp312-win_amd64.whl': 'a040b1769c3917471d0e0b14cf296c1cbfe92df8b6090b5fcf2283104860e47c',
    'platformdirs-4.16.0-py3-none-any.whl': 'b1e850499b77dd0c1d949a34c72f54efa964c59e66eb94bcc9ea05ceeb33dc18',
    'pytools-2026.1.1-py3-none-any.whl': '1f6d9a39c871b6dc761893373792f10b67886c83e38f2aa09b66e11f8c021436',
    'siphash24-1.9-cp312-cp312-win_amd64.whl': '15a094ab55a4f404f6a449b97105a5484a8e13a9ff2acdf7aa7694630cbc244d',
    'typing_extensions-4.16.0-py3-none-any.whl': '481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8',
}
APP = ['manual.html', 'raw_formats.py', 'intent_client.py', 'chatgpt_auth.py', 'identity.py', 'film_mcp.py', 'codex_bridge.py', 'references.py', 'codex_link.js', 'codex_panel.js', 'codex_panel.css',
       'app.py', 'browse_preview.py', 'browser.css', 'browser.js', 'transfer.css', 'transfer.js', 'export_set.js',
       'gpu_manager.py', 'gpu_engine.py', 'film_kernels.cl', 'gpu_settings.js', 'gpu_settings.css',
       'virtual_scanner.py', 'optical_print.py', 'film_response.py', 'spectral_data.py', 'emulsion.py', 'film_density.py',
       'film_lab.py', 'film_calibration.py', 'calibrate_scan.css', 'calibrate_scan.js', 'film_library.py', 'film_library.js', 'film_library.css',
       'camera_look.py', 'corrections.py', 'desktop.py', 'development.py', 'export_sizes.py', 'gradation.py',
       'imaging.py', 'index.html', 'local_light.py', 'lens_tools.py', 'lens_tools.css', 'lens_tools.js',
       'brush.py', 'brush.js', 'brush.css', 'film_effects.py', 'film_border.py', 'film_fog.py',
       'film_effects.js', 'film_effects.css', 'studio.js', 'studio.css', 'viewing.css', 'viewing.js', 'output_finish.py', 'editor_api.css',
       'sessions.py', 'sessions.css', 'sessions.js', 'repairs.py', 'repairs.css', 'repairs.js', 'editor_api.js',
       'curve_editor.css', 'edit_history.js', 'curve_editor.js', 'subject.js', 'subject.css',
       'straighten.py', 'straighten.js', 'straighten.css',
       'color_tools.js', 'color_tools.css', 'color_grade.py', 'highlight_color.py',
       'monochrome.py', 'print_curve.py', 'optics.py', 'darkroom.css', 'darkroom.js',
       'infrared.py', 'ir_sheet.py', 'portra.py', 'portra_d65.npy', 'scan_grain.py', 'stocks.py']


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fetch():
    CACHE.mkdir(exist_ok=True, parents=True)
    for name, (prefix, expected) in DATA.items():
        target = CACHE / name
        if not target.exists():
            download = target.with_suffix('.part')
            with urllib.request.urlopen(prefix + name, timeout=90) as src, download.open('wb') as dst:
                shutil.copyfileobj(src, dst)
            if sha(download) != expected:
                raise ValueError('Unexpected contents of ' + name)
            download.replace(target)
        if sha(target) != expected:
            raise ValueError('Check cached ' + name)
    requirements = (ROOT / 'requirements.txt').read_text().lower().split()
    hashes = ['=='.join(name.split('-')[:2]) + ' --hash=sha256:' + value
              for name, value in WHEELS.items()]
    if sorted(requirements) != sorted(line.split()[0] for line in hashes):
        raise ValueError('Update the Windows wheel pins to match requirements.txt')
    lock = BUILD / 'windows.lock'
    lock.write_text('\n'.join(hashes) + '\n')
    if any(not (CACHE / name).exists() for name in WHEELS):
        subprocess.run([sys.executable, '-m', 'pip', 'download', '--no-deps', '--only-binary=:all:',
                        '--require-hashes', '--platform', 'win_amd64', '--implementation', 'cp',
                        '--python-version', '3.12', '--abi', 'cp312', '--dest', CACHE, '-r', lock],
                       check=True)
    for name, expected in WHEELS.items():
        if sha(CACHE / name) != expected:
            raise ValueError('Check cached wheel ' + name)


def compile_script(filename, *options):
    prefix = '/' if os.name == 'nt' else '-'
    subprocess.run([MAKENSIS, prefix + 'V2', *(prefix + opt for opt in options), filename],
                   cwd=PACK, check=True)


def stage():
    if DEST.exists():
        shutil.rmtree(DEST)
    app, runtime = DEST / 'app', DEST / 'runtime'
    app.mkdir(parents=True)
    runtime.mkdir()
    for name in APP:
        shutil.copyfile(ROOT / name, app / name)
    gallery = app / 'manual-images'
    gallery.mkdir()
    for image in (ROOT / 'manual-images').glob('*.jpg'):
        shutil.copyfile(image, gallery / image.name)
    # Use a single version for the running editor, launcher and installer.
    (app / 'packaging').mkdir()
    shutil.copyfile(PACK / 'version.nsh', app / 'packaging' / 'version.nsh')
    for name in ['README.md', 'CODEX.md', 'PROCESS.md', 'THIRD-PARTY.md']:
        shutil.copyfile(ROOT / name, DEST / name)
    for name in DATA:
        if name.endswith('.zip'):
            with ZipFile(CACHE / name) as z:
                z.extractall(runtime)
        else:
            shutil.copyfile(CACHE / name, DEST / name)
    (runtime / 'python312._pth').write_bytes(b'python312.zip\r\n.\r\nLib\\site-packages\r\n')
    packages = runtime / 'Lib' / 'site-packages'
    for name in WHEELS:
        with ZipFile(CACHE / name) as z:
            if any('.data/' in path or path.endswith('.pth') for path in z.namelist()):
                raise ValueError('Review wheel layout before installing ' + name)
            z.extractall(packages)
    # The LibRaw DLL imports the ordinary MSVCP140 name. The NumPy wheel
    # also needs its original hashed filename, so keep both copies.
    msvcp, = (packages / 'numpy.libs').glob('msvcp140-*.dll')
    shutil.copyfile(msvcp, runtime / 'msvcp140.dll')
    compile_script('launcher.nsi')


def package():
    files, dirs = [], []
    size = 0
    for path in sorted(DEST.rglob('*')):
        relative = str(PureWindowsPath(path.relative_to(DEST)))
        if not relative.isascii() or '"' in relative or '$' in relative:
            raise ValueError('Review installer path ' + relative)
        if path.is_dir():
            dirs.append(relative)
        else:
            size += path.stat().st_size
            files.append(relative)
    # Never recursively remove an install directory. Preserve user-created files.
    with (BUILD / 'remove.nsh').open('w', encoding='ascii') as script:
        for name in files:
            if name != r'runtime\python312.dll':
                print(f'Delete "$INSTDIR\\{name}"', file=script)
        for name in reversed(dirs):
            print(f'RMDir "$INSTDIR\\{name}"', file=script)
    OUT.mkdir(exist_ok=True)
    print(f'Building {len(files)} files, {size/2**20:.1f} MiB installed', flush=True)
    compile_script('installer.nsi', f'DPAYLOAD_KB={(size + 1023)//1024}')
    setup = OUT / f'Digital-Film-Setup-{VERSION}-x64.exe'
    digest = sha(setup)
    setup.with_suffix('.exe.sha256').write_text(f'{digest}  {setup.name}\n', encoding='ascii')
    print(setup, digest)


if __name__ == '__main__':
    fetch()
    stage()
    package()
