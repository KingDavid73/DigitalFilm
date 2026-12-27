# Digital Film

**[Download the Windows x64 installer](https://github.com/KingDavid73/DigitalFilm/releases/download/v0.1.0/Digital-Film-Setup-0.1.0-x64.exe)** · [Release notes and checksum](https://github.com/KingDavid73/DigitalFilm/releases/tag/v0.1.0)

A local RAW editor for Windows x64. Open a Fujifilm RAF, choose a stock, inspect the grain at 100%, then export an sRGB JPEG or a 16-bit ProPhoto RGB TIFF. The editor also accepts JPEG, PNG and supported RGB TIFF files.

## Install

Run **Digital-Film-Setup-0.1.0-x64.exe** on 64-bit Windows 10 or 11. It installs into your user account, adds Digital Film to Start and offers a desktop shortcut. Setup includes a private Python runtime, the RAW decoder and all image processing packages. It performs a small JPEG and TIFF export test before finishing.

The installer is unsigned. Windows may identify the publisher as unknown. Compare its SHA-256 with the supplied checksum if you need to check the file.

Launch **Digital Film** from Start. It opens a dedicated Chrome window when available, then tries Edge or the default browser. Processing runs on the same computer. The interface talks to a local service at 127.0.0.1 with a session-specific address. Closing the last editor window ends the session after a short delay. Export edits you want to keep before closing.

## Develop a photo

1. Select **Open photo** or drop photos on the Digital Film shortcut. Arrow keys switch frames. Settings follow each photo while its session is open.
2. The GFX 50R starts in **Standard** with 19 stocks. X-E1 RAFs start in **590 nm IR** with seven looks. For an unconverted X-E1 choose Standard. The camera model alone cannot identify a filter conversion.
3. Start with the **Fast** preview, adjust light, temperature, tint and saturation, and use the grid to compare stocks. **Before** toggles the edited base conversion. Film strength spans 0–300%.
4. For the orange-filter Aerochrome reference, use **590 nm IR → Aerochrome 1443 → River**. Leave **Stock grain** at 100%. Open **Grain → Aerochrome** to add the optional scan texture. Choose **Full size** and **100%** for a native crop.
5. Choose a long edge and output format, then export. A JPEG or TIFF contains the combined grain layers. The original file stays untouched.

**Open photo** and files passed directly to the launcher export into a **Developed** folder next to the originals. Dropping onto the browser window uses temporary copies. The installed app saves those exports under **Pictures → Digital Film → Developed**. Repeated exports get unique names.

To remove the application, close all editor windows, wait a few seconds and select Digital Film in Windows Installed apps. Photos and exports stay in place. The dedicated browser profile under `%LOCALAPPDATA%\Digital Film\Browser` is separate from the installed program files.

## Run from source

The older convenience launchers are still included for development. With 64-bit Python 3.12 installed on Windows, double-click **Start Digital Film.cmd**. This path uses a local virtual environment, downloads dependencies on first use and opens a browser tab. **Compare 590nm Sample.cmd** is a separate batch comparison helper. [Source launcher instructions](START-HERE.txt) cover both.

For development with a Python 3.12 environment, use the following commands from the repository root.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -v
python desktop.py --self-test
python desktop.py
```

## Build the Windows installer

Install Python 3.12 with pip and [NSIS 3.11](https://nsis.sourceforge.io/) with its amd64-unicode target. Set the `MAKENSIS` environment variable to the compiler path if it is outside PATH and the normal Windows installation location. Run the following from the repository root.

```sh
python packaging/build.py
```

The build checks the SHA-256 of every downloaded archive. It stages the embedded interpreter, Windows x64 wheels, editor and license notices, compiles the launcher, then writes Setup and its checksum to `dist/`. It can also cross-compile from Linux with NSIS. No photos are needed. The installed runtime can be tested on Windows with the following PowerShell command.

```powershell
$dir = Join-Path $env:LOCALAPPDATA 'Programs\Digital Film'
& "$dir\runtime\python.exe" -B "$dir\app\desktop.py" --self-test
```

The [Windows build for v0.1.0](https://github.com/KingDavid73/DigitalFilm/actions/runs/52170708352) passed a clean installation, two image exports, ten regression tests and removal on a Windows runner. The installer test runs without a display. The native file picker and interactive editing still need a manual Windows check.

The Windows workflow runs when the version file changes on main or when started manually. It publishes a release for this repository only after the Windows tests pass. Set a new version in `packaging/version.nsh` before publishing another build.

See [the processing notes](PROCESS.md) for film models, infrared limitations, calibration and sources, and [third-party notices](THIRD-PARTY.md) for components.
