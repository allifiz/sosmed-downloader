@echo off
rem Jalankan aplikasi dari kode sumber (membuat .venv bila belum ada).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3.13 -m venv .venv || py -3 -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
)
start "" .venv\Scripts\pythonw.exe -m app
