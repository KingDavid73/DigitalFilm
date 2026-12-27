@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0Start Digital Film.cmd" goto incomplete
if not exist "%~dp0ir_sheet.py" goto incomplete
set "DIGITAL_FILM_COMPARE_590=1"
call "%~dp0Start Digital Film.cmd" %*
exit /b %errorlevel%

:incomplete
echo Extract the entire Digital Film ZIP before comparing infrared photos.
pause
exit /b 1
