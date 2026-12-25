@echo off
cd /d "%~dp0"
set "VENV=%LOCALAPPDATA%\AutOmap\venv"
if not exist "%VENV%\Scripts\pythonw.exe" (
  echo First start: setting up AutOmap ...
  call "%~dp0Setup_AutOmap.bat" nopause
)
if not exist "%VENV%\Scripts\pythonw.exe" exit /b 1
start "" "%VENV%\Scripts\pythonw.exe" -m automap.gui
