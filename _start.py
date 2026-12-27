"""Bootstrap the Windows app in its own virtual environment."""

import os
from pathlib import Path
import subprocess
import sys
import sysconfig


ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / "Scripts" / "python.exe"


def probe():
    if sys.implementation.name != "cpython" or not (3, 11) <= sys.version_info[:2] <= (3, 13):
        return 1
    if sysconfig.get_platform() != "win-amd64" or sysconfig.get_config_var("Py_GIL_DISABLED"):
        return 1

    import tkinter
    import venv

    if Path(sys.prefix) == VENV:
        import pip
    else:
        import ensurepip
    window = tkinter.Tk()
    window.withdraw()
    window.destroy()
    return 0


def dependencies_ready():
    from importlib.metadata import PackageNotFoundError, version

    try:
        for pin in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
            name, expected = pin.split("==")
            if version(name) != expected:
                return False
    except PackageNotFoundError:
        return False
    return True


def start(paths):
    origin = Path(os.environ.get("DIGITAL_FILM_ORIGIN", os.getcwd()))
    args = [str(origin / path) for path in paths]
    try:
        local = Path(sys.prefix) == VENV
        if not local:
            print("Setting up Digital Film in this folder...", flush=True)
            subprocess.run([sys.executable, "-I", "-m", "venv", VENV], check=True)
        if not local or not dependencies_ready():
            print("Downloading Digital Film packages...", flush=True)
            subprocess.run(
                [PYTHON, "-I", "-m", "pip", "install", "--disable-pip-version-check",
                 "--only-binary=:all:", "-r", ROOT / "requirements.txt"],
                check=True,
            )
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Setup failed: {error}")
        print("Check your internet connection and write access to the extracted folder.")
        print("If you moved this folder, rename its .venv folder and run the launcher again.")
        return 1
    return subprocess.call([PYTHON, "-E", "-s", "app.py", *args], cwd=ROOT)


if __name__ == "__main__":
    if sys.argv[1] == "--probe":
        sys.exit(probe())
    sys.exit(start(sys.argv[2:]))
