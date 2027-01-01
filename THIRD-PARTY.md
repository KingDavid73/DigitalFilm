# Components included with Digital Film

The installer includes unmodified Windows binaries from the sources below. The build script pins their hashes and retains package license files alongside the binaries. It adds a private search path for the embedded interpreter and a second copy of the Microsoft C++ runtime DLL from NumPy under its original name for LibRaw.

- [CPython 3.12.10](https://www.python.org/downloads/release/python-31210/) includes its license and component notices in `runtime/LICENSE.txt`.
- [NumPy 2.3.5](https://pypi.org/project/numpy/2.3.5/) and [SciPy 1.16.3](https://pypi.org/project/scipy/1.16.3/) include their licenses and additional library notices under `runtime/Lib/site-packages` in their respective `.dist-info/LICENSE.txt` files.
- [Pillow 12.0.0](https://pypi.org/project/pillow/12.0.0/), [tifffile 2025.10.16](https://pypi.org/project/tifffile/2025.10.16/) and [rawpy 0.26.1](https://pypi.org/project/rawpy/0.26.1/) supply license files under their respective `.dist-info/licenses` folders.
- [LibRaw 0.22.0](https://www.libraw.org/download) is loaded as a separate shared library by rawpy. The distribution includes its LGPL 2.1 text in `rawpy-0.26.1.dist-info/licenses/LICENSE.LibRaw` and the upstream source archive `LibRaw-0.22.0.tar.gz` in the application directory. See the [rawpy build files](https://github.com/letmaik/rawpy/tree/v0.26.1) for Windows build details. An ABI-compatible replacement may be used at `runtime/Lib/site-packages/rawpy/raw_r.dll`.
- [PyJWT 2.13.0](https://pypi.org/project/PyJWT/2.13.0/), [cryptography 50.0.0](https://pypi.org/project/cryptography/50.0.0/), [CFFI 2.1.1](https://pypi.org/project/cffi/2.1.1/) and [pycparser 3.0](https://pypi.org/project/pycparser/3.0/) support ChatGPT sign-in. Their license files are included under their respective `.dist-info/licenses` folders.
- [NSIS](https://nsis.sourceforge.io/) builds the installer and small Windows launcher.

Optional GPU processing uses [PyOpenCL 2026.1.5](https://pypi.org/project/pyopencl/2026.1.5/) and the Khronos OpenCL ICD loader supplied in its Windows wheel. The graphics driver supplies the OpenCL device implementation. The wheel’s MIT license, component notices and Apache License 2.0 are in `runtime/Lib/site-packages/pyopencl-2026.1.5.dist-info/licenses/LICENSE`.

PyOpenCL also uses [platformdirs 4.16.0](https://pypi.org/project/platformdirs/4.16.0/), [pytools 2026.1.1](https://pypi.org/project/pytools/2026.1.1/) and [typing_extensions 4.16.0](https://pypi.org/project/typing-extensions/4.16.0/). Their license files are in the respective `.dist-info/licenses` folders. [siphash24 1.9](https://pypi.org/project/siphash24/1.9/) is distributed under the Apache License 2.0, included in the PyOpenCL license file above.

The optional Portra daylight table was computed offline from Kodak spectral sensitivity curves and CIE observer and illuminant data obtained via [Colour 0.4.7](https://pypi.org/project/colour-science/0.4.7/). See the [processing notes](PROCESS.md#optional-daylight-response) for sources. The installer contains the resulting film response table. The generator's extra tools are only needed to rebuild that table.

Film and camera names identify the intended visual references. Digital Film is an independent project.

## Manual illustrations

The aircraft photograph “Zlín Z-142C AF” by Bazdesh comes from the [original GFX 50R RAF and discussion](https://discuss.pixls.us/t/zlin-z-142c-af-shot-on-gfx50r-mitakon-65-1-4/60410). The photograph, developed variations, crops and illustrated screenshots in `manual-images` are under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Adaptations include Digital Film processing, resizing, cropping and interface overlays.
