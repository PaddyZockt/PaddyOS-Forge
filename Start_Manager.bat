@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe manager.py
if errorlevel 1 pause
