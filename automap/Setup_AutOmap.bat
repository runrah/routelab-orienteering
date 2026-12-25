@echo off
setlocal
cd /d "%~dp0"
title AutOmap setup
set "VENV=%LOCALAPPDATA%\AutOmap\venv"
echo ==== AutOmap setup (Windows) ====
echo Installs AutOmap's Python packages in its own environment:
echo   %VENV%
echo Your WSL / Conda training environment is not touched.
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3 was not found. Install Python 3.10, 3.11 or 3.12 from https://www.python.org/downloads/
  echo ^(tick "Add python.exe to PATH" and keep "tcl/tk and IDLE" ticked^), then run this file again.
  goto :fail
)
%PY% -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if errorlevel 1 (
  echo This Python is too old or has no tkinter ^(tcl/tk^). Use Python 3.10 - 3.12 from python.org.
  goto :fail
)

if not exist "%VENV%\Scripts\python.exe" (
  echo Creating the environment ...
  %PY% -m venv "%VENV%"
  if errorlevel 1 goto :fail
)
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :fail
"%VENV%\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail

if /i not "%~1"=="nopause" (
  echo.
  set /p TORCH=Install PyTorch with CUDA 12.8 for the neural network ^(about 3 GB, NVIDIA GPU^)? [y/N] 
)
if /i "%TORCH%"=="y" (
  "%VENV%\Scripts\python.exe" -m pip install torch --index-url https://download.pytorch.org/whl/cu128
  if errorlevel 1 goto :fail
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\make_shortcut.ps1" -Venv "%VENV%" -Program "%~dp0" >nul 2>nul
echo.
echo Setup done. Start AutOmap with the "AutOmap" shortcut on the desktop or with AutOmap.bat.
if /i not "%~1"=="nopause" pause
exit /b 0

:fail
echo.
echo Setup did not finish. See the messages above.
pause
exit /b 1
