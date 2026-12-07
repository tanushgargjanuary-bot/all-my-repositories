@echo off
REM Start the local Debian-to-Arch converter on Windows.
REM Double-click this file, or run it from a terminal.
REM
REM It uses only Python's standard library: nothing to install beyond Python.
REM The window stays open while the converter runs; close it to stop.
REM
REM Note on style: goto labels are used instead of "if (...) else (...)" blocks
REM because %ERRORLEVEL% inside a block is expanded when the block is parsed,
REM not when it runs - a classic batch-file bug that gets the check wrong.

setlocal
REM This file lives in tools\windows, so the repository root is two levels up.
cd /d "%~dp0..\.."

where py >nul 2>&1
if not errorlevel 1 goto use_py

where python >nul 2>&1
if not errorlevel 1 goto use_python

echo.
echo Python was not found on this computer.
echo   1. Install it from https://www.python.org/downloads/windows/
echo   2. During setup, tick "Add python.exe to PATH".
echo   3. Run this file again.
echo.
pause
exit /b 1

:use_py
set "PY=py -3"
goto check_zstd

:use_python
set "PY=python"

:check_zstd
echo Checking Python...
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if errorlevel 1 goto old_python

echo Optional: reading zstd-compressed packages needs one extra package.
%PY% -c "import zstandard" >nul 2>&1
if errorlevel 1 echo   zstandard is not installed - such packages will be reported as unreadable, never guessed.

echo Starting the converter...
set "PYTHONPATH=%CD%\src"
%PY% -m odp_core.cli converter-serve --yes-i-want-this %*
echo.
echo The converter has stopped.
pause
exit /b 0

:old_python
echo.
echo Python 3.11 or newer is required.
%PY% --version
echo Install a newer Python from https://www.python.org/downloads/windows/
echo.
pause
exit /b 1
