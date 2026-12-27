# Components included with Digital Film

The installer includes unmodified Windows binaries from the sources below. The build script pins their hashes and retains package license files alongside the binaries. It adds a private search path for the embedded interpreter and a second copy of the Microsoft C++ runtime DLL from NumPy under its original name for LibRaw.

- [CPython 3.12.10](https://www.python.org/downloads/release/python-31210/) includes its license and component notices in `runtime/LICENSE.txt`.
- [NumPy 2.3.5](https://pypi.org/project/numpy/2.3.5/) and [SciPy 1.16.3](https://pypi.org/project/scipy/1.16.3/) include their licenses and additional library notices under `runtime/Lib/site-packages` in their respective `.dist-info/LICENSE.txt` files.
- [Pillow 12.0.0](https://pypi.org/project/pillow/12.0.0/), [tifffile 2025.10.16](https://pypi.org/project/tifffile/2025.10.16/) and [rawpy 0.26.1](https://pypi.org/project/rawpy/0.26.1/) supply license files under their respective `.dist-info/licenses` folders.
- [LibRaw 0.22.0](https://www.libraw.org/download) is loaded as a separate shared library by rawpy. The distribution includes its LGPL 2.1 text in `rawpy-0.26.1.dist-info/licenses/LICENSE.LibRaw` and the upstream source archive `LibRaw-0.22.0.tar.gz` in the application directory. See the [rawpy build files](https://github.com/letmaik/rawpy/tree/v0.26.1) for Windows build details. An ABI-compatible replacement may be used at `runtime/Lib/site-packages/rawpy/raw_r.dll`.
- [NSIS](https://nsis.sourceforge.io/) builds the installer and small Windows launcher.

Film and camera names identify the intended visual references. Digital Film is an independent project.
