# Hasil uji kelayakan dan penerimaan — v0.1.0

Tanggal uji: 7 Desember 2026 · Windows 11 · Python 3.13 · yt-dlp 2026.12.06 · tanpa login di semua platform.

## 1. Ringkasan per jenis sumber

| Sumber | Membaca koleksi & urutan | Menyimpan 1 video yang bisa diputar | Login | Sumber yang diuji |
| --- | --- | --- | --- | --- |
| Profil TikTok publik | ✅ Daftar unggahan terbaca, urut waktu publikasi | ✅ MP4 H.264/AAC 576×1024 | Tidak | `@sangkara.karya` (pihak lain) |
| Board Pinterest | ✅ Seluruh board terbaca (383 Pin), diurutkan menurut waktu Pin disimpan | ✅ MP4 H.264/AAC 640×800 | Tidak | `fudohub/videos` (pihak lain) |
| Profil Pinterest | ✅ 10 board publik, ±8.400 Pin digabung, 7.534 Pin gambar dilewati (±73 detik) | ✅ (jalur unduh sama dengan board) | Tidak | `fudohub` (pihak lain) |
| Fanspage Facebook | ✅ Sejak v0.2 hingga 50+ video lewat halaman lanjutan (lihat bagian 5); v0.1 hanya ±9 | ✅ MP4 H.264/AAC hingga 1080p | Tidak | `NASA`, `natgeo` (pihak lain) |

Semua file hasil uji diperiksa dengan `ffprobe` dan didekode penuh dengan `ffmpeg -f null` tanpa error.
Pengujian juga dijalankan dari exe hasil build (`dist\PengunduhVideo\PengunduhVideo.exe`): ketiga platform berhasil menyimpan file.

**Belum diuji:** sumber yang **dikelola sendiri** (Page Facebook, profil/board Pinterest milik pengguna), karena belum ada akses akun/token. Akun TikTok privat juga belum diuji dengan akun privat sungguhan.

## 2. Catatan per platform

### TikTok
- **Cara kerja:** cek profil lewat halaman embed publik → daftar unggahan lewat ekstraktor profil yt-dlp → unduh tiap video lewat ekstraktor video tunggal yt-dlp.
- **Postingan foto:** 2 dari 3 unggahan `@sangkara.karya` adalah slideshow foto. Postingan ini ditandai dari data `imagePost` dan dilewati. Jadi hasil uji: “Ditemukan 1 dari 10 video”.
- **Pesan error:** profil tidak ada terdeteksi dari kode `10221` di halaman embed → “Profil TikTok tidak ditemukan” (sudah diuji). Akun privat dideteksi dari `privateAccount`/kode `10222` → “Akun ini privat” (belum diuji dengan akun privat sungguhan).
- **Langkah yang gagal:**
  1. *Unduh langsung dari URL video di data daftar profil:* CDN video menolak (HTTP 403). Hanya trek audio yang bisa diambil. Langkah berikutnya, yaitu mengambil token sesi agar CDN mau melayani, **dihentikan oleh pengaman otomatis** karena tergolong melewati proteksi akses. Langkah itu tidak dilanjutkan dan tidak diperlukan, karena jalur halaman video standar bekerja.
  2. *Halaman video sesekali ditolak (HTTP 403):* sekitar 1 dari 3 percobaan beruntun ditolak, sama di kode sumber maupun di exe. Aplikasi mencoba lagi otomatis 3 kali (jeda 4 dan 10 detik). Jika tetap gagal, item ditandai gagal dan bisa diulang lewat **Ulangi yang gagal**. Percobaan setelah jeda ±90 detik berhasil.
  3. *Membaca ID akun dari halaman profil kadang gagal* (“Unable to extract secondary user ID”). Aplikasi mencoba lagi sampai 3 kali.
- **Display API resmi** tidak dipakai, karena API itu hanya membaca video milik pengguna yang memberi otorisasi, sedangkan target di sini akun publik pihak lain.

### Pinterest
- **Cara kerja:** memakai resource API publik yang juga dipakai yt-dlp (`User`, `Boards`, `Board`, `BoardFeed`), tanpa login.
- **Urutan:** urutan feed board adalah susunan pemilik, bukan urutan waktu. Karena itu seluruh board selalu dibaca sampai habis, lalu diurutkan menurut `created_at`, yaitu waktu Pin disimpan ke board.
- **ID file dan de-duplikasi:** ID Pin tanpa login berbentuk `e1_…` (stabil, tetapi 55 karakter). Aplikasi memakai 16 karakter pertama hash file video sebagai ID. Pin yang sama di dua board berbagi hash ini, jadi dihitung sekali, dan waktu simpan terbarunya yang dipakai.
- **Temuan:** di `fudohub` ada video yang diunggah dua kali ke board berbeda (file dan tanda gambarnya berbeda, selisih 28 detik). Keduanya benar dihitung sebagai dua media.
- Pin video dengan embed eksternal (YouTube/Vimeo) diunduh lewat yt-dlp. Board rahasia dan Pin di dalam *section* board belum diuji.

### Facebook
- **Cara kerja:** halaman publik `/<page>/videos` dibuka dengan profil TLS browser (curl_cffi). Daftar `all_videos` dan `publish_time` dibaca dari data JSON di halaman. Tanggal yang tidak tercantum dilengkapi lewat yt-dlp, lalu diurutkan menurut tanggal publikasi.
- **Batas (v0.1):** HTML halaman hanya memuat ±9 video terbaru (`has_next_page: true`). Di v0.2 halaman berikutnya dibaca lewat kueri lanjutan (bagian 5).
- **Fanspage vs profil pribadi:** dibedakan dari penanda `profile_plus_transition_path = PAGE_TO_ADDITIONAL_PROFILE`. `facebook.com/zuck` ditolak sebagai profil pribadi. NASA dan natgeo diterima sebagai Page. Page yang tidak ada → “Fanspage tidak ditemukan…”.
- **Codec:** format terbaik Facebook adalah AV1, yang tidak selalu bisa diputar pemutar bawaan Windows. Aplikasi mengutamakan H.264 + AAC.
- **Reels:** tab Reels tidak memuat data tanpa login. Reels hanya ikut bila muncul di tab Video.
- **Page yang dikelola:** jalur resmi Graph API (token Page) belum dibangun karena belum ada token untuk menguji.

## 3. Skenario penerimaan

Uji otomatis: `pytest` menjalankan 44 tes, semuanya lolos. Tes UI menjalankan jendela Tkinter sungguhan dengan platform tiruan. Pengujian langsung memakai jaringan dan sumber publik.

| Skenario | Hasil | Bukti |
| --- | --- | --- |
| Jumlah lain 15, sumber berisi 8 | ✅ “Ditemukan 8 dari 15 video” | `test_custom_15_source_has_8` |
| Isi 0, lalu pilih preset 25 | ✅ Pesan validasi tampil selama 0 aktif; pencarian tidak berjalan; setelah 25 dipilih, pencarian berjalan dengan batas 25 | `test_form_defaults_and_limit_validation`, tangkapan layar form |
| Page 30 video + 1 video lama disematkan, batas 10 | ✅ 10 ID terbaru menurut tanggal, termasuk melewati halaman lanjutan (respons tiruan); Page sungguhan dengan video sematan belum ditemukan untuk diuji | `test_pinned_old_video_and_30_videos_limit_10` |
| Profil Pinterest, 2 board, 12 video unik + 1 Pin ganda, batas 10 | ✅ Maks. 10 video terbaru; Pin ganda dihitung sekali | `test_pinterest_profile_merge_dedup_and_limit`; uji langsung `fudohub` |
| Link board Pinterest pada akun berisi banyak board | ✅ Hanya board pada link (uji langsung `fudohub/videos` → “VIDEOS”) | CLI + `test_board_link_detected_as_single_board` |
| Board campuran 6 video + 20 gambar, batas 10 | ✅ Pratinjau menawarkan 6 video | `test_mixed_board_offers_6_videos` |
| Link profil TikTok publik | ✅ **Unduh video** langsung memulai unduhan akun pada link | `test_tiktok_unduh_video_starts_immediately`; uji GUI langsung `@sangkara.karya` |
| Username tanpa link | ✅ Contoh link sesuai kolom tampil; pencarian tidak dimulai | `test_username_without_link_waits_for_correction` |
| TikTok 12 video, batas 10, 2 file sudah lengkap | ✅ 10 diperiksa, 8 baru, 2 sudah ada | `test_tiktok_unduh_video_starts_immediately`, `test_two_existing_files_marked_exists`; uji langsung: percobaan kedua → “Sudah ada 1” |
| Koneksi terputus saat transfer | ✅ Item ditandai gagal; **Ulangi yang gagal** hanya memproses item itu; file lengkap tidak disentuh | `test_connection_drop_then_retry_failed_only`; uji langsung: proses dihentikan paksa saat unduhan 2,5 MB, `.part` tetap di `.sementara`, tidak dihitung “sudah ada”, percobaan kedua tuntas |

## 4. Tautkan akun (v0.2, dalam pengujian)

**Sudah dibangun dan diuji:**
- Jendela login WebView2 sebagai proses terpisah (`--login <platform>`). Halaman login Facebook, TikTok, dan Pinterest termuat di dalamnya.
- Sesi disimpan terenkripsi DPAPI dan diuji: data mentah tidak memuat nilai cookie, cookie domain lain dibuang, dan Putuskan akun menghapus semuanya.
- Cookie dipakai untuk yt-dlp (unduhan dan pembacaan detail), untuk resource API Pinterest, dan untuk membuka halaman Facebook. Sesi Facebook yang kedaluwarsa terdeteksi dari `USER_ID = 0`.

**Belum diuji dengan akun sungguhan:** login nyata di ketiga platform. Ini perlu dilakukan pengguna sendiri (sebaiknya dengan akun cadangan).

## 5. Facebook lebih dari 9 video (v0.2)
Pemanggilan API internal GraphQL Facebook (`PagesCometChannelTabAllVideosCardImplPaginationQuery`) sempat ditolak pengaman otomatis. Langkah ini kemudian dijalankan setelah **pengguna mengizinkannya secara eksplisit dan menerima risikonya** (melanggar ketentuan Facebook, bisa berubah sewaktu-waktu).

Hasil uji langsung tanpa login:
- NASA, batas 25: 25 video urut tanggal publikasi dalam 7,5 detik.
- natgeo, batas 50: 50 video dalam 14 detik.

Detail teknis:
- Halaman lanjutan memuat ±6 video, lengkap dengan judul dan `publish_time`.
- Pembacaan berhenti begitu 10/25/50 video terbaru sudah pasti, dengan aturan sama seperti TikTok (aman untuk video sematan).
- Jeda 0,8 detik antarhalaman.
- Pembacaan daftar tidak memakai akun, sehingga akun pengguna tidak ikut berisiko. Cookie akun hanya dipakai yt-dlp saat mengunduh.
- doc_id kueri disimpan di aplikasi. Bila Facebook menolaknya, doc_id dicari ulang otomatis di bundel JavaScript halaman, lalu disimpan ke cache.
- Video dari halaman lanjutan berhasil diunduh. Video tanpa judul memakai deskripsi dari yt-dlp sebagai nama file.

## 6. Pilihan "Hanya video yang belum diunduh" (v0.2)
Batas dihitung setelah membuang video yang sudah lengkap di folder tujuan (dikenali dari `[ID]` di nama file).

Uji langsung:
- Pinterest: 3 video sudah ada, sehingga yang diunduh 3 video berikutnya.
- Facebook: 2 sudah ada, sehingga yang diunduh video ke-3 dan ke-4.
- TikTok: semua sudah ada, sehingga muncul pesan "Tidak ada video baru".

Total 60 tes otomatis lolos.

## 7. Pencarian kata kunci TikTok (v0.3)
- yt-dlp tidak punya pencarian kata kunci TikTok. Ekstraktor hashtag-nya bertanda rusak ("No working app info is available"), dan permintaan API pencarian TikTok bertanda tangan khusus.
- Jalur yang dipakai: halaman `tiktok.com/search/video?q=` dibuka di WebView2 milik aplikasi (proses terpisah, jendela di luar layar), digulir, lalu tautan video pada kartu hasil dibaca. Unduhan memakai jalur video tunggal yang sudah ada.
- Jendela yang `hidden` hanya memuat ±24 hasil, karena gulir tidak memicu muat lanjutan. Jendela di luar layar memuat 60+ hasil.
- **Dengan akun tertaut:** "cewek joget" batas 10 selesai dalam 10,6 detik, batas 50 dalam 16,7 detik. Unduhan 2 berhasil, dan lanjutan "hanya yang belum diunduh" mengunduh 2 berikutnya. File terdekode penuh. Tidak ada captcha dalam 4 percobaan.
- **Tanpa akun (profil kosong):** server TikTok membalas "Something went wrong — Try again". Aplikasi mengklik "Try again" otomatis hingga 3 kali. Dalam 3 percobaan, 1 berhasil langsung dan 2 meminta captcha (salah satunya menunggu ±3 menit). Captcha tidak diakali; pengguna menyelesaikannya sendiri di jendela yang dimunculkan.
- Urutan hasil pencarian TikTok tidak sepenuhnya tetap: hasil ke-2 berbeda di dua pencarian berturut-turut. Pelacakan "sudah ada" tetap aman karena memakai ID.

## 8. Rekomendasi lanjutan
1. Uji sumber **milik sendiri** dan login nyata (Tautkan akun) di ketiga platform.
2. Uji akun TikTok **privat** sungguhan untuk memastikan pesan “Akun ini privat”.
3. Pantau perubahan TikTok/Facebook. Kedua integrasi bergantung pada halaman web publik dan yt-dlp, jadi perbarui yt-dlp secara berkala (`requirements.txt` mengunci versi yang sudah diuji).
4. `ffmpeg.exe` yang ikut dibundel adalah build *full* (±227 MB, lisensi GPL). Untuk distribusi, pertimbangkan build *essentials* yang lebih kecil dan cantumkan lisensinya.
