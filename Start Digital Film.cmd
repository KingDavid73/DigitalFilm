@echo off
setlocal DisableDelayedExpansion
set "DIGITAL_FILM_ORIGIN=%CD%"
pushd "%~dp0" || exit /b 1
for %%F in (app.py corrections.py imaging.py infrared.py ir_sheet.py portra.py scan_grain.py stocks.py index.html) do if not exist "%%F" goto incomplete
if not exist "requirements.txt" goto incomplete
if not exist "_start.py" goto incomplete

for %%P in (".venv\Scripts\python.exe" "py -3.12" "py -3.13" "py -3.11" "python") do (
    %%~P -I _start.py --probe >nul 2>&1
    if not errorlevel 1 (
        set "python_cmd=%%~P"
        goto run
    )
)
echo Digital Film needs 64-bit CPython 3.11, 3.12 or 3.13 with Tk.
echo Install the standard Windows 64-bit Python 3.12 installer for your user:
echo https://www.python.org/downloads/release/python-31210/
echo Include Tcl/Tk and IDLE, pip, and the Python launcher or Add Python to PATH.
echo Then double-click Start Digital Film again.
goto failed

:incomplete
echo Extract the entire Digital Film ZIP to a writable folder before starting.
goto failed

:run
%python_cmd% -I _start.py --start %*
if errorlevel 1 goto failed
popd
exit /b 0

:failed
popd
pause
exit /b 1
