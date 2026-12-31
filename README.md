# Digital Film

**[Download the Windows x64 installer](https://github.com/KingDavid73/DigitalFilm/releases/download/v0.3.0/Digital-Film-Setup-0.3.0-x64.exe)** · [Release notes and checksum](https://github.com/KingDavid73/DigitalFilm/releases/tag/v0.3.0)

A local RAW editor for Windows x64. Open a Fujifilm RAF, choose a stock, inspect the grain at 100%, then export an sRGB JPEG or a 16-bit ProPhoto RGB TIFF. The editor also accepts JPEG, PNG and supported RGB TIFF files.

## Install

Close any running Digital Film windows and wait a few seconds before upgrading. Run **Digital-Film-Setup-0.3.0-x64.exe** on 64-bit Windows 10 or 11. It installs into your user account, adds Digital Film to Start and offers a desktop shortcut. Setup includes a private Python runtime, the RAW decoder and all image processing packages. It performs a small JPEG and TIFF export test before finishing.

The installer is unsigned. Windows may identify the publisher as unknown. Compare its SHA-256 with the supplied checksum if you need to check the file.

Launch **Digital Film** from Start. It opens a dedicated Chrome window when available, then tries Edge or the default browser. Processing runs on the same computer. The interface talks to a local service at 127.0.0.1 with a session-specific address. Closing the last editor window ends the session after a short delay. Export edits you want to keep before closing.

## What's new in 0.3.0

The new controls start at the 0.2.0 look. Each photo keeps its own settings for the session.

- **Color → Vibrance** runs from −100% to +100%. Raise it to lift muted colors while keeping stronger colors and warm skin tones in check. **Saturation** adjusts colors more evenly.
- **Color → Color crossover** lets shadows and highlights take on different casts. Click **Off** for the usual scan, **Shared slope** for the 100% trial setting or **Strong** for 200%. It works on all 21 color stocks, including six 590 nm IR looks. The effect depends on the stock.
- **Portra 400 → Development** offers **EI 400 · Normal**, **EI 800 · Push +1** and **EI 200 · Pull −1**. Each includes the exposure index change. To isolate development, compare either one with **Normal** at the same EI. Leave the Exposure slider alone for this comparison.
- **Daylight spectral model** is an optional Portra 400 experiment. It estimates how the film layers might respond to the colors in the photo under daylight. See [model assumptions and limits](PROCESS.md#color-and-development-in-030).

### Recreate the GFX 50R trial

Choose Portra 400 at 100% strength. Use Auto exposure, As shot white balance, Sharpening and Noise reduction on, and **35 mm** scale. Set Vibrance and Saturation to zero. Leave Interlayer effect and Scan grain off. Use **Full size** and **100%** to inspect texture.

| Look | Development | Color crossover | Daylight spectral model | Stock grain |
| --- | --- | --- | --- | --- |
| Shared slope | EI 400 · Normal | 100% | Off | Off |
| Push one stop | EI 800 · Push +1 | 0% | Off | Off |
| Combined + grain | EI 800 · Push +1 | 100% | On | Original at 100% |

## Stock grain and film scale

The **Grain** tab has three controls for the stock itself. They work independently of the optional Scan grain finish.

- **Emulsion** starts on **Auto**. It estimates texture for Fast, Fit and the comparison grid. At 100% and on export it computes separate fast, medium and slow grain populations in every film record. **Full** also does this in reduced previews. Both modes give the same export at a given resolution. **Original** uses the 0.1.0 grain model.
- **Film scale** starts at **645**. Try **35 mm** for more enlargement at the same framing. It also changes how far light spreads and how large halos appear on stocks with halation.
- **Interlayer effect** is an optional, subtle adjustment to color at edges during development. It works with Stock grain off. Single-record black-and-white stocks skip it.

To reproduce 0.1.0, choose Original, 645 and leave Interlayer effect off. The new model uses statistical estimates. No GPU or additional downloads are needed. See [the model notes](PROCESS.md#emulsion-and-development-in-020) for limitations.

## Develop a photo

1. Select **Open photo** or drop photos on the Digital Film shortcut. Arrow keys switch frames. Settings follow each photo while its session is open.
2. The GFX 50R starts in **Standard** with 19 stocks. X-E1 RAFs start in **590 nm IR** with seven looks. For an unconverted X-E1 choose Standard. The camera model alone cannot identify a filter conversion.
3. Start with the **Fast** preview, adjust light and color, and use the grid to compare stocks. **Before** toggles the edited base conversion. Film strength spans 0–300%.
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

The [Windows workflow](https://github.com/KingDavid73/DigitalFilm/actions/workflows/windows.yml) runs when the version file changes on main or when started manually. It checks installation, the displayed version, JPEG and TIFF rendering, regression tests and clean removal. Publication follows successful tests. These automated tests do not operate the Windows file picker.

For a feature release, increment the minor version and reset the patch number in `packaging/version.nsh`. Use a new patch number for fixes. This single file supplies the installer, launcher and editor versions. Update the download links and features above in the same change.

See [the processing notes](PROCESS.md) for film models, infrared limitations, calibration and sources, and [third-party notices](THIRD-PARTY.md) for components.
