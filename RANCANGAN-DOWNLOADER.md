# Rancangan aplikasi desktop pengunduh video

Spesifikasi implementasi v0.6 untuk Allief dan Claude. Tujuan pengguna adalah menempel link fanspage Facebook, profil TikTok publik, profil Pinterest, atau board Pinterest, memilih jumlah video terbaru, lalu menyimpan semuanya ke komputer dalam satu tindakan. Dokumen ini mendefinisikan pengalaman yang dituju. Dukungan unduhan per platform masih perlu dibuktikan.

## Cakupan versi pertama

- **Desktop:** Windows menjadi target pengembangan, distribusi, dan pengujian versi pertama.
- **Facebook:** pengguna dapat memasukkan link fanspage yang mereka kelola atau link fanspage publik pihak lain.
- **Pinterest:** link profil dan link board berlaku untuk sumber yang dikelola pengguna maupun sumber publik pihak lain.
- **TikTok:** sumbernya adalah link profil akun publik.

## Kebutuhan dari Allief

- Beranda menyediakan tiga pilihan: Fanspage Facebook, Pinterest, dan TikTok.
- Memilih platform membuka form khusus sumber tersebut.
- Pengguna menentukan batas sebelum mengunduh, misalnya 10 video terbaru dari satu fanspage.
- Satu klik mengunduh seluruh hasil dalam batas yang dipilih.

## Form dan alur yang diusulkan

| Platform | Input wajib | Video yang dicari |
| --- | --- | --- |
| Fanspage Facebook | **Link fanspage Facebook** | Video yang diterbitkan Page itu. Usulan mencakup Reels jika integrasi mendukungnya. |
| Pinterest | Satu kolom **Link profil atau board Pinterest** | Link profil mencakup board yang dapat diakses pada profil itu. Link board hanya mencakup board tujuan. Pin gambar dilewati. |
| TikTok | **Link profil TikTok publik**, misalnya `https://www.tiktok.com/@sangkara.karya` | Video yang dipublikasikan akun tersebut. Postingan foto dan repost dilewati. |

Pada Pinterest, kedua jenis input memakai kolom yang sama. Bedakan link profil dan link board secara otomatis. Contoh isian: `https://www.pinterest.com/contohkreator/` atau `https://www.pinterest.com/contohkreator/inspirasi/`. Tampilkan nama profil atau board yang terdeteksi agar pengguna bisa mengecek sasaran tanpa harus memilih mode.

Pada TikTok, pengguna menempel link profil publik, memilih batas, lalu menekan **Unduh video**. Aplikasi mencari unggahan video publik terbaru dan langsung memulai unduhan ke folder tujuan. Akun target boleh milik pihak lain. Jika akun privat, tampilkan “Akun ini privat”. Jika profil tidak ditemukan, tampilkan “Profil TikTok tidak ditemukan”. Jika koneksi gagal, tawarkan coba lagi.

Ketiga form menampilkan pilihan **10 / 25 / 50 / Jumlah lain** dengan **10** terpilih saat form dibuka. Memilih **Jumlah lain** membuka kolom angka untuk bilangan bulat minimal 1. Jika isian kosong atau tidak valid, tampilkan “Isi jumlah video dengan bilangan bulat minimal 1” sebelum pencarian dimulai. Saat pengguna kembali ke preset, gunakan nilai preset yang aktif.

Folder tujuan sudah terisi folder Unduhan pengguna dan bisa diganti. Untuk username tanpa link, link platform lain, atau link satu konten (postingan, video, Reel, Pin), tampilkan contoh link yang sesuai dengan kolom. Pada Facebook, pastikan tujuan link adalah fanspage sebelum menampilkan hasil. Pada Pinterest, petunjuknya berbunyi “Tempel link profil atau board Pinterest.”

1. Pengguna memilih **Fanspage Facebook**, menempel tautan Page, memilih **10 terbaru**, lalu mengeklik **Cari video**.
2. Tampilkan nama Page dan jumlah video yang ditemukan. Di bawahnya, tampilkan judul atau ID dan tanggal tiap video agar pengguna bisa mengecek sumber serta urutannya.
3. Jika ditemukan 7, tulis “Ditemukan 7 dari 10 video” dan beri tombol **Unduh 7 video**. Jika kosong, jelaskan apakah sumber memang kosong, membutuhkan login, atau gagal dibaca.
4. Saat unduhan berjalan, tampilkan kemajuan per file dan total yang sudah diproses. Di akhir, tampilkan jumlah berhasil, sudah ada, dan gagal. Sediakan **Buka folder** dan, jika relevan, **Ulangi yang gagal**.

## Arti “terbaru” dan batas jumlah

- Facebook dan TikTok mengikuti waktu publikasi asli. Posisi video sematan tidak mengubah urutan. Untuk Pinterest, usulannya mengikuti waktu Pin ditambahkan ke board. Untuk link profil Pinterest, gabungkan Pin video lintas board, hitung ID yang sama satu kali dengan waktu penambahan paling baru, lalu terapkan batas ke hasil gabungan. Jika kronologi tidak bisa dipastikan, beri label “sesuai urutan sumber” sebelum pengguna mengunduh.
- Batas berlaku setelah menyaring jenis media dan menghapus ID ganda. Contohnya, bila 10 entri pertama berisi 4 foto dan 6 video, lanjutkan pencarian ke halaman berikutnya sampai memperoleh 10 video unik atau mencapai akhir sumber.
- Hentikan pencarian lebih awal hanya jika urutan sumber menjamin hasil terbaru. Bila pembacaan terputus, tampilkan jumlah sementara serta pilihan mencoba kembali. Jangan menyimpulkan koleksi habis.
- Untuk TikTok, tetapkan daftar saat pencarian selesai dan gunakan daftar itu untuk seluruh unduhan. Untuk alur dengan pratinjau, bekukan daftar saat pratinjau selesai. Bila ada unggahan baru sesudahnya, tombol unduh tetap memproses daftar yang dilihat pengguna.
- Jika 2 dari 10 file sudah ada di folder tujuan, hasilnya 8 unduhan baru dan 2 sudah ada. Jika satu file gagal, pengguna bisa mengulang item itu tanpa mengunduh ulang file yang berhasil.

## Hasil di komputer

Kelompokkan file menurut platform dan nama sumber, misalnya `Unduhan/Facebook/Nama Fanspage/`. Gunakan judul yang aman untuk nama file ditambah ID media agar dua video berjudul sama tetap tersimpan. Pertahankan ekstensi yang sesuai dengan isi media. Selama transfer, gunakan file sementara. Tandai berhasil dan ubah ke nama akhir sesudah transfer selesai. File yang terputus tidak boleh dianggap sudah ada pada percobaan berikutnya.

## Kelayakan yang perlu Claude buktikan

Untuk tiap platform, uji dua kemampuan secara terpisah untuk setiap jenis sumber dalam cakupan: (1) membaca koleksi dan menetapkan urutan yang benar, (2) menyimpan satu video yang bisa diputar di komputer. Catat apakah sumber milik sendiri atau pihak lain, apakah login diperlukan, dan jenis video yang berhasil. Tautan pratinjau atau embed saja belum memenuhi kriteria unduhan.

| Platform | Hal yang perlu diperiksa |
| --- | --- |
| Facebook | Uji Page yang dikelola dan Page publik pihak lain secara terpisah. Meta mendokumentasikan batas akses field sumber video pada Page Post dan jalur terpisah untuk Reels. [Referensi Page Post](https://developers.facebook.com/docs/graph-api/reference/page-post/) |
| Pinterest | Uji link profil dan link board pada akun yang dikelola pengguna. Ulangi kedua pengujian pada sumber publik pihak lain. Periksa batas gabungan, pemilahan Pin gambar/video, dasar pengurutan, dan ketersediaan file video. [Panduan board dan Pin](https://developers.pinterest.com/docs/work-with-organic-content-and-users/create-boards-and-pins/) |
| TikTok | Display API mendokumentasikan daftar video terbaru milik pengguna yang memberi otorisasi. Uji link profil akun publik pihak lain tanpa koneksi ke akun pemilik. Pastikan hasilnya berupa file video yang bisa diputar. [Panduan Display API](https://developers.tiktok.com/doc/display-api-get-started) |

Jika pencarian bisa dilakukan tetapi file tidak tersedia untuk sumber itu, tampilkan alasannya pada langkah yang sedang berjalan. Untuk TikTok, laporkan keterbatasan integrasi jika alur unduhan melalui link profil publik belum dapat dijalankan. Untuk Facebook dan Pinterest, catat kebutuhan login berdasarkan hasil uji masing-masing jenis sumber.

## Urutan implementasi yang diusulkan

1. Validasi sumber contoh untuk ketiga platform. Catat hasil aktual sebelum memilih pustaka pengunduh.
2. Bangun satu alur lengkap dari form sampai file lokal pada platform pertama yang terbukti bekerja. Gunakan komponen bersama untuk batas jumlah, folder, pratinjau, antrean, dan ringkasan. Tempatkan logika pencarian dan pengambilan media pada modul masing-masing platform.
3. Sambungkan platform berikutnya ke alur yang sama. Verifikasi pada Windows bahwa file dapat diputar, folder dapat dibuka, dan percobaan kedua melewati file yang sudah lengkap.

## Contoh penerimaan

| Skenario | Hasil yang diharapkan |
| --- | --- |
| Pilih **Jumlah lain**, isi 15, sumber hanya berisi 8 video | Setelah sumber selesai dibaca, tampilkan “Ditemukan 8 dari 15 video” dan proses kedelapan video sesuai alur platform. |
| Isi 0 pada **Jumlah lain**, lalu pilih preset 25 | Selama 0 aktif, tampilkan pesan validasi. Setelah preset dipilih, form bisa diproses dengan batas 25. |
| Page berisi 30 video dan satu video lama disematkan, batas 10 | Pratinjau berisi 10 ID terbaru sesuai tanggal publikasi. |
| Link profil Pinterest, batas 10, dua board berisi 12 video unik dan satu Pin yang sama di kedua board | Tampilkan maksimal 10 video terbaru dari hasil gabungan. Pin yang sama dihitung sekali. |
| Link board Pinterest, akun memiliki beberapa board | Hasil hanya memuat video dari board pada link. |
| Board campuran berisi 6 video dan 20 gambar, batas 10 | Pratinjau menawarkan 6 video setelah seluruh board terbaca. |
| Link profil TikTok publik | Menekan **Unduh video** memulai proses untuk akun pada link. |
| Username tanpa link pada salah satu form | Tampilkan contoh link yang sesuai dan tunggu koreksi sebelum memulai pencarian. |
| Profil TikTok berisi 12 video, batas 10, dua file sudah lengkap | Sepuluh item diperiksa, delapan file baru disimpan, dua ditandai sudah ada. |
| Koneksi terputus saat transfer satu file | File itu ditandai gagal. Aksi ulang memproses item gagal dan mempertahankan file yang sudah lengkap. |
