# Arus · Pengunduh Video (Windows)

Aplikasi desktop untuk menyimpan video terbaru dari **fanspage Facebook**, **profil/board Pinterest**, dan **TikTok** (profil publik atau kata kunci). Spesifikasi: `RANCANGAN-DOWNLOADER.md`. Hasil uji: `HASIL-UJI-KELAYAKAN.md`.

## Instalasi

### Cara cepat (tanpa memasang Python)
1. Buka halaman [Releases](https://github.com/allifiz/sosmed-downloader/releases), unduh `Arus-PengunduhVideo-<versi>-windows-x64.zip`.
2. Klik kanan zip → **Extract All**. Jangan jalankan langsung dari dalam zip.
3. Buka `PengunduhVideo\PengunduhVideo.exe`. Bila muncul peringatan Windows SmartScreen, pilih **Info lainnya → Tetap jalankan** (exe belum ditandatangani digital).

### Dari kode sumber
**Kebutuhan:**
- Windows 10/11 64-bit dengan Microsoft Edge WebView2 Runtime. Sudah ada di Windows 11; untuk Windows 10 unduh dari https://developer.microsoft.com/microsoft-edge/webview2/ bila aplikasi tidak mau terbuka.
- [Python 3.13 64-bit](https://www.python.org/downloads/). Saat instalasi, centang **Add python.exe to PATH** dan biarkan **py launcher** tercentang.
- [Git](https://git-scm.com/download/win), atau unduh kode lewat tombol **Code → Download ZIP** di GitHub.
- ffmpeg (disarankan): dibutuhkan untuk video yang gambar dan suaranya terpisah (sebagian Facebook dan Pinterest).

**Langkah:**
1. Ambil kode sumber. Buka Command Prompt atau PowerShell, lalu:
   ```
   git clone https://github.com/allifiz/sosmed-downloader.git
   cd sosmed-downloader
   ```
2. Pasang ffmpeg. Unduh `ffmpeg-release-essentials.zip` dari https://www.gyan.dev/ffmpeg/builds/, ekstrak, lalu salin `bin\ffmpeg.exe` ke folder `tools\` di dalam proyek (buat foldernya bila belum ada) sehingga menjadi `tools\ffmpeg.exe`. Cara lain: `winget install Gyan.FFmpeg` lalu buka ulang terminal.
3. Jalankan aplikasi:
   ```
   run.bat
   ```
   (atau klik dua kali `run.bat` di Explorer). Saat pertama kali, `run.bat` membuat lingkungan Python `.venv` dan memasang dependensi dari `requirements.txt`; butuh internet dan beberapa menit. Setelah itu jendela **Arus** terbuka. Pembukaan berikutnya langsung tanpa memasang ulang.

**Cara manual** (bila ingin menjalankan langkahnya sendiri):
```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m app
```

**Memeriksa instalasi:**
```
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m app.cli pinterest https://www.pinterest.com/fudohub/videos/ --limit 1 --download --folder %TEMP%\uji-arus
```
Semua tes harus lolos, dan perintah kedua mengunduh satu video ke `%TEMP%\uji-arus`.

### Membuat exe sendiri
```
.venv\Scripts\python -m pip install -r requirements-dev.txt
build.bat
```
Hasilnya di `dist\PengunduhVideo\`. ffmpeg dari `tools\ffmpeg.exe` (atau dari PATH) ikut disalin. Bila folder dipindah, salin seluruh folder `dist\PengunduhVideo`, bukan exe-nya saja.

### Masalah yang sering muncul
| Gejala | Penyelesaian |
|---|---|
| `'py' is not recognized` / "Python tidak ditemukan" | Pasang Python 3.13 dari python.org dengan py launcher, lalu buka ulang terminal. |
| `run.bat` berhenti saat memasang dependensi | Periksa koneksi internet, lalu jalankan `run.bat` lagi. Bila tetap gagal, hapus folder `.venv` dan ulangi. |
| Jendela tidak muncul / kosong | Pasang atau perbarui Microsoft Edge WebView2 Runtime. Detail error ada di `%LOCALAPPDATA%\PengunduhVideo\app.log`. |
| Video gagal dengan pesan ffmpeg | Pastikan `tools\ffmpeg.exe` ada, atau `ffmpeg -version` berjalan di terminal. |
| Pencarian TikTok kata kunci meminta captcha | Tautkan akun TikTok di form TikTok, atau selesaikan captcha di jendela yang muncul. |

## Pemakaian
1. Di Beranda, pilih **Fanspage Facebook**, **Pinterest**, atau **TikTok**.
2. Tempel link. Aplikasi langsung menampilkan sasaran yang terdeteksi (misalnya board atau profil Pinterest), atau contoh link bila isian belum sesuai.
3. Pilih **10 / 25 / 50 / Jumlah lain** dan folder tujuan (bawaan: folder Unduhan).
4. Facebook/Pinterest: tekan **Cari video**, periksa daftarnya, lalu tekan **Unduh N video**. TikTok: tekan **Unduh video**; daftar dibekukan saat pencarian selesai dan unduhan langsung dimulai.
   TikTok punya pilihan **Cari dari: Profil / Kata kunci**. Dengan kata kunci (misalnya `cewek joget`), aplikasi mengambil N video teratas menurut urutan pencarian TikTok dan menyimpannya di `TikTok\Pencarian - <kata kunci>`. Aturan lainnya sama.
   Centang **Hanya video yang belum diunduh** agar batas dihitung dari video yang belum ada di folder tujuan. Dengan begitu, menjalankan ulang "10 terbaru" melanjutkan ke 10 video berikutnya yang lebih lama.
5. Di akhir, ringkasan menampilkan jumlah berhasil, sudah ada, dan gagal. Tersedia tombol **Buka folder** dan **Ulangi yang gagal**.

### Tautkan akun (opsional)
Setiap form punya tombol **Tautkan akun**. Tombol ini membuka jendela login platform di dalam aplikasi (memakai Microsoft Edge WebView2, sudah ada di Windows 10/11), jadi tidak bergantung pada browser default. Setelah login berhasil, jendela tertutup sendiri.
- Kata sandi tidak disimpan. Yang disimpan hanya cookie sesi, terenkripsi Windows DPAPI di `%LOCALAPPDATA%\PengunduhVideo\sesi\`, dan hanya bisa dibuka oleh akun Windows yang sama.
- **Putuskan akun** menghapus sesi sekaligus profil jendela login.
- Peringatan: unduhan otomatis dengan akun yang login bisa melanggar ketentuan platform dan memicu pembatasan akun. Sebaiknya gunakan akun cadangan.
- Login lewat Google/Apple di dalam jendela tertanam bisa ditolak penyedianya. Gunakan login email/nomor ponsel.

File disimpan sebagai `Unduhan\<Platform>\<Nama sumber>\<judul> [<ID>].mp4`. Selama transfer, file berada di subfolder tersembunyi `.sementara` dan baru dipindah ke nama akhir setelah selesai, sehingga file yang terputus tidak pernah dianggap sudah ada.

## Struktur kode
```
app/
  core/        models, validasi link (urls), batas jumlah (limits),
               nama file & folder (paths), antrean unduhan (downloader)
  platforms/   tiktok.py, pinterest.py, facebook.py  (pencarian + pengambilan media)
               base.py  (pengunduh bersama berbasis yt-dlp; mengutamakan H.264+AAC)
  ui/controller.py  logika layar (Beranda, form, pratinjau, progres, hasil) tanpa ketergantungan tampilan
  ui/webapp.py      jendela WebView2 + jembatan JS <-> Python
  ui/web/           tampilan HTML/CSS/JS sesuai desain Figma "Arus"; ikon/ilustrasi SVG dari desain,
                    font Inter (SIL Open Font License) dibundel
  tiktok_search_window.py, login_window.py  jendela pembantu (proses terpisah)
  cli.py       mode baris perintah untuk pengujian
tests/         skenario penerimaan + uji alur layar (controller)
```

## Pengujian
```
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m app.cli pinterest https://www.pinterest.com/fudohub/videos/ --limit 3 --download --folder C:\tmp\uji
PengunduhVideo.exe --cli tiktok https://www.tiktok.com/@sangkara.karya --download   (keluaran ke pengunduh-cli.txt)
```
Log aplikasi: `%LOCALAPPDATA%\PengunduhVideo\app.log`.

## Keterbatasan yang diketahui
- Facebook: halaman berikutnya dibaca lewat API internal yang juga dipakai browser saat menggulir (bukan API resmi). Bila Facebook mengubahnya, aplikasi mencoba mencari kueri baru secara otomatis; bila gagal, hasilnya ditandai sementara.
- Pencarian kata kunci TikTok dijalankan di jendela browser WebView2 yang disembunyikan di luar layar, karena yt-dlp tidak mendukung pencarian TikTok. Tanpa akun tertaut, TikTok sering meminta captcha. Bila itu terjadi, jendela muncul dan captcha harus diselesaikan sendiri. Urutan hasil bisa sedikit berubah antarpencarian.
- Halaman video TikTok sesekali menolak akses (HTTP 403). Aplikasi mencoba lagi otomatis; bila masih gagal, gunakan **Ulangi yang gagal** beberapa saat kemudian.
- Sumber yang dikelola sendiri dan akun TikTok privat belum diuji. Lihat `HASIL-UJI-KELAYAKAN.md`.

## Lisensi
Kode aplikasi ini dirilis dengan lisensi MIT (lihat `LICENSE`). Paket rilis Windows menyertakan komponen pihak ketiga dengan lisensinya masing-masing, termasuk FFmpeg (GPLv3); lihat `LISENSI-PIHAK-KETIGA.txt`.
