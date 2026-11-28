@echo off
setlocal
cd /d "%~dp0"
py -3 -m venv .venv
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m unittest discover -s tests -v
if errorlevel 1 goto fail
.venv\Scripts\python.exe tools\versioninfo.py version_info.txt
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed --noupx --version-file version_info.txt --name PaddyOSForge --icon assets\paddyos.ico --add-data "assets;assets" manager.py
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip freeze > build-dependencies.txt
echo Fertig: dist\PaddyOSForge\PaddyOSForge.exe
pause
exit /b 0
:fail
echo Build abgebrochen. Fehler oben beachten.
pause
exit /b 1
