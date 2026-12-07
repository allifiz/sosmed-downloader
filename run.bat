@echo off
rem Jalankan Arus dari kode sumber. Saat pertama kali: membuat .venv dan memasang dependensi.
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
  where py >nul 2>nul || (
    echo Python tidak ditemukan. Pasang Python 3.13 64-bit dari https://www.python.org/downloads/
    echo lalu centang "Add python.exe to PATH" dan "py launcher" saat instalasi.
    pause
    exit /b 1
  )
  echo Membuat lingkungan Python (.venv^)...
  py -3.13 -m venv .venv || py -3 -m venv .venv || (
    echo Gagal membuat .venv.
    pause
    exit /b 1
  )
)

rem Pasang ulang dependensi bila belum lengkap atau requirements.txt berubah.
fc /b requirements.txt .venv\terpasang.txt >nul 2>nul || (
  echo Memasang dependensi, mohon tunggu...
  .venv\Scripts\python -m pip install --upgrade pip >nul
  .venv\Scripts\python -m pip install -r requirements.txt || (
    echo Pemasangan dependensi gagal. Periksa koneksi internet lalu jalankan run.bat lagi.
    pause
    exit /b 1
  )
  copy /y requirements.txt .venv\terpasang.txt >nul
)

if not exist tools\ffmpeg.exe (
  where ffmpeg >nul 2>nul || echo Peringatan: ffmpeg tidak ditemukan. Sebagian video butuh ffmpeg, lihat README bagian Instalasi.
)

start "" .venv\Scripts\pythonw.exe -m app
