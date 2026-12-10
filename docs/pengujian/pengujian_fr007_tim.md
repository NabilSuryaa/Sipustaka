# Dokumentasi Pengujian FR007 Reservasi Buku

**Penguji:** Nirma
**Waktu pengujian:** Desember 2026
**Lingkungan:** Python 3.13, Django 6.1.3, SQLite di memori (`sipustaka_project.test_settings`)
**Berkas tes:** `backend/katalog/tests_reservasi.py`
**Perintah:** `python manage.py test katalog.tests_reservasi --settings=sipustaka_project.test_settings -v 2`
**Bukti:** `docs/pengujian/hasil_fr007_tim.txt`
**Ringkasan:** 24 skenario dijalankan, 22 lulus, 2 gagal. Dua kegagalan adalah temuan celah pada kode, bukan kesalahan tes.

Tes dijalankan terhadap alur reservasi yang sudah ada di `backend/katalog/views.py` tanpa mengubah kode tersebut. Login memakai `force_login`, dan hash password dibuat ringan (MD5) hanya selama tes agar cepat.

## A. Membuat reservasi

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| R01 | Anggota mereservasi buku yang stoknya 0 | Kode 302 ke Pinjaman Saya, reservasi berstatus menunggu | Sesuai harapan | Lulus |
| R02 | Anggota mereservasi buku yang stoknya masih ada | Tidak ada reservasi, kembali ke Detail Buku | Sesuai harapan | Lulus |
| R03 | Anggota yang sama mereservasi buku yang sama dua kali | Hanya 1 reservasi tersimpan | Sesuai harapan | Lulus |
| R04 | Pustakawan mencoba mereservasi | Kode 403, tidak ada reservasi | Sesuai harapan | Lulus |
| R05 | Akses tombol reservasi lewat GET | Kode 405 | Sesuai harapan | Lulus |
| R06 | Reservasi tanpa login | Kode 302 ke halaman login, tidak ada reservasi | Sesuai harapan | Lulus |
| R07 | Reservasi untuk id buku yang tidak ada | Kode 404 | Sesuai harapan | Lulus |
| R08 | Anggota antrean ke-2 membuka Detail Buku | Kode 200, tampil "antrean ke-2" | Sesuai harapan | Lulus |

## B. Pengembalian buku

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| R09 | Buku dikembalikan, ada 2 antrean | Antrean pertama siap_diambil dengan pickup_deadline = hari ini + batas konfigurasi, antrean kedua tetap menunggu, stok tetap 0 | Sesuai harapan | Lulus |
| R10 | Buku dikembalikan tanpa antrean | Stok bertambah 1 | Sesuai harapan | Lulus |

## C. Pembatalan dan kedaluwarsa

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| R11 | Anggota membatalkan reservasi menunggu miliknya | Status dibatalkan, stok tetap 0 | Sesuai harapan | Lulus |
| R12 | Anggota membatalkan reservasi milik anggota lain | Status tidak berubah | Sesuai harapan | Lulus |
| R13 | Reservasi siap_diambil dibatalkan, ada antrean berikutnya | Berikutnya siap_diambil, stok tetap 0 | Sesuai harapan | Lulus |
| R14 | Reservasi siap_diambil dibatalkan, tanpa antrean | Stok menjadi 1 | Sesuai harapan | Lulus |
| R15 | Reservasi yang sudah dibatalkan dibatalkan lagi | Status tetap dibatalkan, stok tidak berubah | Sesuai harapan | Lulus |
| R16 | Pustakawan memilih "Lewati antrean" pada reservasi lewat batas ambil | Status kedaluwarsa, antrean berikutnya siap_diambil | Sesuai harapan | Lulus |
| R17 | Aksi kedaluwarsa pada reservasi yang belum lewat batas | Dicatat dibatalkan, bukan kedaluwarsa | Sesuai harapan | Lulus |

## D. Peminjaman buku reservasi

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| R18 | Pemilik reservasi siap_diambil dipinjamkan | Peminjaman dibuat, reservasi selesai, stok tetap 0 | Sesuai harapan | Lulus |
| R19 | Buku ditahan untuk anggota 1 (stok 0), anggota 2 dipinjamkan | Ditolak, tidak ada Peminjaman | Sesuai harapan | Lulus |

## E. Halaman Kelola Reservasi

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| R20 | Pustakawan membuka Kelola Reservasi | Kode 200, memuat nama pemesan | Sesuai harapan | Lulus |
| R21 | Anggota membuka Kelola Reservasi | Kode 403 | Sesuai harapan | Lulus |
| R22 | Filter status selesai | Hanya reservasi selesai yang tampil | Sesuai harapan | Lulus |

## F. Temuan celah

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| C01 | Anggota yang sedang meminjam buku (status dipinjam) mereservasi buku itu | Reservasi ditolak, jumlah reservasi 0 | Reservasi tetap dibuat (jumlah 1) | **Gagal (temuan)** |
| C02 | Buku 2 eksemplar: satu ditahan untuk anggota 1, satu bebas (stok 1). Anggota 2 dipinjamkan | Peminjaman anggota 2 berhasil | Ditolak, tidak ada Peminjaman | **Gagal (temuan)** |

**Analisis temuan**

- **C01.** `reservasi_buku` tidak memeriksa pinjaman aktif anggota. Anggota yang sedang memegang buku bisa mengantre untuk buku yang sama. Usulan: periksa `Peminjaman` dengan id_anggota, id_buku, dan status_transaksi `dipinjam` sebelum membuat reservasi.
- **C02.** `_catat_peminjaman` menolak anggota selain pemilik reservasi siap_diambil tanpa melihat apakah masih ada eksemplar bebas. Pada buku multi-eksemplar, anggota lain ditolak padahal ada stok. Usulan: tolak hanya bila jumlah eksemplar bebas kurang dari atau sama dengan jumlah reservasi siap_diambil.
- **Asumsi C02.** Kode menahan eksemplar tanpa mengubah `jumlah_tersedia`, jadi stok 1 dengan satu reservasi siap_diambil dibaca sebagai satu eksemplar masih bebas. Bila tim menetapkan model stok yang berbeda, skenario ini perlu ditinjau ulang.

## G. Catatan teknis

- Tes memakai Django, bukan pytest. Berkas diberi nama `tests_reservasi.py` agar tidak terambil pytest, yang memakai pengaturan khusus FR009.
- Tabel berstatus `managed = False` (Buku, Users, Anggota, Peminjaman) dibuat lewat `schema_editor` selama tes, mengikuti pola tes tim.
- Fitur perpanjangan peminjaman belum ada di kode, sehingga aturan "perpanjangan diblokir bila ada antrean" belum dapat diuji.