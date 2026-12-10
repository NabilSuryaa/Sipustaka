# Dokumentasi Pengujian "Buku Serupa" (FR009) di Detail Buku

**Penguji:** Nirma
**Waktu pengujian:** Desember 2026
**Lingkungan:** Python 3.13, Django 6.1.3, SQLite di memori (`sipustaka_project.test_settings`)
**Berkas tes:** `backend/katalog/tests_buku_serupa.py`
**Perintah:** `python manage.py test katalog.tests_buku_serupa --settings=sipustaka_project.test_settings -v 2`
**Bukti:** `docs/pengujian/hasil_buku_serupa.txt`
**Ringkasan:** 8 skenario dijalankan, 8 lulus, 0 gagal.

Tes memakai service tiruan agar hasil pasti. Mesin `RecommendationService.buku_serupa` sendiri sudah diuji pada UT-09, UT-10, BB-06, dan BB-07.

## A. Unit: fungsi `daftar_buku_serupa` (`backend/ml/serupa.py`)

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| S01 | Model menghasilkan dua buku serupa | Dua item berisi objek Buku asli, kemiripan 83 dan 41 | Sesuai harapan | Lulus |
| S02 | Model melempar ValueError (id tidak dikenal) | Daftar kosong | Sesuai harapan | Lulus |
| S03 | Model melempar error lain | Daftar kosong, tidak ada exception | Sesuai harapan | Lulus |
| S04 | Buku dengan skor kemiripan 0 | Tidak ditampilkan | Sesuai harapan | Lulus |
| S05 | Id dari model tidak ada di tabel Buku | Dilewati, buku lain tetap tampil | Sesuai harapan | Lulus |

## B. Black-box: halaman Detail Buku

| ID | Skenario | Hasil diharapkan | Hasil aktual | Status |
|----|----------|------------------|--------------|--------|
| H01 | Buka Detail Buku, ada dua buku serupa | Kode 200, tampil "Buku serupa", judul dan tautan kedua buku, "Kemiripan 83%", lencana Tersedia dan Dipinjam | Sesuai harapan | Lulus |
| H02 | Tidak ada buku serupa | Kode 200, bagian "Buku serupa" tidak tampil | Sesuai harapan | Lulus |
| H03 | Model gagal dimuat | Kode 200, Detail Buku tetap tampil, tanpa bagian "Buku serupa" | Sesuai harapan | Lulus |

## C. Catatan

- Kegagalan model dicatat di log (muncul sebagai Traceback pada S03 dan H03), tetapi tidak mengganggu halaman. Ini perilaku yang diuji.
- Perubahan pada kode tim hanya 4 baris di `backend/katalog/views.py` dan 1 baris `include` di `frontend/templates/katalog/detail_buku.html`.