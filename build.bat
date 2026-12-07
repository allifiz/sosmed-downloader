@echo off
rem Membuat dist\PengunduhVideo\PengunduhVideo.exe
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3.13 -m venv .venv || py -3 -m venv .venv
)
.venv\Scripts\python -m pip install -r requirements-dev.txt || exit /b 1
.venv\Scripts\pyinstaller --noconfirm --clean --windowed --name PengunduhVideo ^
  --collect-all curl_cffi --collect-submodules yt_dlp --collect-data yt_dlp_ejs ^
  --collect-all webview --collect-all clr_loader --collect-all pythonnet ^
  --add-data "app\ui\web;app\ui\web" ^
  launcher.py || exit /b 1
rem Sertakan ffmpeg bila tersedia (dibutuhkan untuk menggabungkan video+audio terpisah).
if exist tools\ffmpeg.exe (
  copy /y tools\ffmpeg.exe dist\PengunduhVideo\ >nul
) else (
  for /f "delims=" %%F in ('where ffmpeg 2^>nul') do (
    copy /y "%%F" dist\PengunduhVideo\ >nul
    goto :done
  )
)
:done
copy /y LISENSI-PIHAK-KETIGA.txt dist\PengunduhVideo\ >nul
copy /y BACA-SAYA.txt dist\PengunduhVideo\ >nul
copy /y LICENSE dist\PengunduhVideo\LICENSE.txt >nul
echo Selesai: dist\PengunduhVideo\PengunduhVideo.exe
