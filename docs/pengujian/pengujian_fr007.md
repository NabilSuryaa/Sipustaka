# Dokumentasi Pengujian FR007 Reservasi Buku

**Penguji:** Nirma
**Waktu pengujian:** Desember 2026
**Lingkungan:** Python 3.13, Django 6.1.3, SQLite (database uji sementara)
**Perintah:** `python manage.py test reservasi -v 2` (dijalankan dari folder `app`)
**Bukti:** `docs/pengujian/hasil_fr007_lengkap.txt`
**Ringkasan:** 33 tes dijalankan (20 unit, 13 black-box), 33 lulus, 0 gagal. Tes FR009 tetap 23 lulus.

## A. Unit Testing (`app/reservasi/tests.py`)

Data: buku dan anggota kecil buatan sendiri, supaya hasil pasti dan tidak bergantung pada dataset.

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| UT-R01 | Anggota mereservasi buku yang stoknya 0 | Reservasi dibuat, status Menunggu, antrean 1 | Sesuai harapan | Lulus |
| UT-R02 | Anggota mereservasi buku yang stoknya masih ada | Ditolak (ReservasiError), tidak ada reservasi tersimpan | Sesuai harapan | Lulus |
| UT-R03 | Anggota yang sama mereservasi buku yang sama dua kali | Reservasi kedua ditolak, hanya 1 reservasi tersimpan | Sesuai harapan | Lulus |
| UT-R04 | Anggota dengan status tidak aktif mereservasi | Ditolak | Sesuai harapan | Lulus |
| UT-R05 | Anggota yang sedang meminjam buku itu (status dipinjam) mereservasi | Ditolak | Sesuai harapan | Lulus |
| UT-R06 | Tiga anggota berbeda mengantre buku yang sama | Nomor antrean 1, 2, 3 | Sesuai harapan | Lulus |
| UT-R07 | Buku dikembalikan saat ada dua antrean | Antrean pertama Siap diambil, antrean kedua naik ke nomor 1, stok ditahan (0) | Sesuai harapan | Lulus |
| UT-R08 | Batas ambil setelah reservasi Siap diambil | Batas ambil = sekarang + BATAS_AMBIL_HARI (toleransi 1 menit) | Sesuai harapan | Lulus |
| UT-R09 | Buku dikembalikan tanpa antrean | Hook mengembalikan None, stok bertambah 1 | Sesuai harapan | Lulus |
| UT-R10 | Antrean 1 dibatalkan saat masih Menunggu | Status Dibatalkan, antrean 2 menjadi nomor 1 | Sesuai harapan | Lulus |
| UT-R11 | Reservasi Siap diambil dibatalkan, ada antrean berikutnya | Antrean berikutnya Siap diambil, stok tetap 0 | Sesuai harapan | Lulus |
| UT-R12 | Reservasi Siap diambil dibatalkan, tanpa antrean | Stok kembali menjadi 1 | Sesuai harapan | Lulus |
| UT-R13 | Reservasi yang sudah Dibatalkan dibatalkan lagi | Ditolak | Sesuai harapan | Lulus |
| UT-R14 | Batas ambil terlewati dan ada antrean berikutnya | Status Kedaluwarsa, antrean berikutnya Siap diambil, jumlah diproses 1 | Sesuai harapan | Lulus |
| UT-R15 | Batas ambil belum terlewati | Tidak ada yang kedaluwarsa, status tetap Siap diambil | Sesuai harapan | Lulus |
| UT-R16 | Reservasi Siap diambil diselesaikan | Status Selesai, stok tidak berubah | Sesuai harapan | Lulus |
| UT-R17 | Reservasi Menunggu diselesaikan | Ditolak | Sesuai harapan | Lulus |
| UT-R18 | Pengecekan antrean (untuk blok perpanjangan) | False tanpa antrean, True bila ada yang Menunggu, False setelah dibatalkan | Sesuai harapan | Lulus |
| UT-R19 | Reservasi baru setelah reservasi lama dibatalkan | Reservasi baru berhasil, status Menunggu | Sesuai harapan | Lulus |
| UT-R20 | Anggota punya pinjaman lama berstatus dikembalikan, lalu mereservasi | Tidak ditolak, reservasi berhasil | Sesuai harapan | Lulus |

## B. Black-Box Testing (`app/reservasi/tests_blackbox.py`)

Data: hasil `seed_sipustaka` (katalog asli). Buku "Enormous Room" (id 1), anggota AGT-0001, AGT-0002, AGT-0003.
Kondisi awal tiap skenario: AGT-0001 Siap diambil, AGT-0002 Menunggu (antrean 1), AGT-0003 Menunggu (antrean 2).

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| BB-R01 | Buka `/kelola-reservasi/` | Kode 200, tampil judul buku, kode anggota, dan status | Sesuai harapan | Lulus |
| BB-R02 | Periksa tombol aksi pada tabel | Tombol Selesaikan 1 buah (hanya Siap diambil), Batalkan 3 buah | Sesuai harapan | Lulus |
| BB-R03 | Filter `?status=Menunggu` | Hanya AGT-0002 dan AGT-0003 tampil | Sesuai harapan | Lulus |
| BB-R04 | Cari "Enormous", lalu cari "zzzzxx" | Cari pertama menampilkan reservasi, cari kedua menampilkan pesan "Belum ada reservasi yang cocok." | Sesuai harapan | Lulus |
| BB-R05 | Filter status tidak valid (`?status=Ngawur`) | Tidak error, semua reservasi tampil | Sesuai harapan | Lulus |
| BB-R06 | Buka halaman tanpa reservasi | Kode 200, tampil pesan "Belum ada reservasi yang cocok." | Sesuai harapan | Lulus |
| BB-R07 | Batalkan reservasi AGT-0001 (Siap diambil) | Kode 302, AGT-0001 Dibatalkan, AGT-0002 Siap diambil, AGT-0003 antrean 1, stok tetap 0 | Sesuai harapan | Lulus |
| BB-R08 | Selesaikan reservasi AGT-0001 | Kode 302, status Selesai, stok tidak berubah | Sesuai harapan | Lulus |
| BB-R09 | Selesaikan reservasi AGT-0002 (Menunggu) | Tampil pesan kesalahan, status tetap Menunggu | Sesuai harapan | Lulus |
| BB-R10 | Batalkan reservasi yang sama dua kali | Tampil pesan "sudah tidak aktif" | Sesuai harapan | Lulus |
| BB-R11 | Batas ambil AGT-0001 dilewatkan, lalu klik Proses Kedaluwarsa | Pesan "1 reservasi diubah menjadi Kedaluwarsa.", AGT-0001 Kedaluwarsa, AGT-0002 Siap diambil | Sesuai harapan | Lulus |
| BB-R12 | Akses endpoint aksi lewat GET (tautan biasa) | Kode 405, data tidak berubah | Sesuai harapan | Lulus |
| BB-R13 | Batalkan reservasi dengan id yang tidak ada | Kode 404 | Sesuai harapan | Lulus |

## C. Catatan teknis

- FR007 diuji dengan pelari tes Django karena membutuhkan database; FR009 diuji dengan pytest. Berkas black-box diberi nama `tests_blackbox.py` agar tidak terambil pytest.
- Pada black-box test, hash password dibuat ringan (MD5) hanya selama tes, karena seed membuat 469 akun. Tanpa itu tes memakan sekitar 1000 detik, dengan itu sekitar 18 detik. Seed dan database asli tidak diubah.
- Tes unit memakai data kecil agar hasil pasti. Black-box memakai data katalog asli.