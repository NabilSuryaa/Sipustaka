# Dokumentasi Model Rekomendasi Buku (FR009)

**Penyusun:** Nirma Ayu Suryaningtyas
**Kode model:** `backend/ml/` (kelas `RecommendationService` di `model.py`)
**Bukti evaluasi:** `docs/model/hasil_evaluasi.txt`

## 1. Tujuan dan skenario

Model menyediakan tiga hal:

1. **Rekomendasi untuk anggota.** Daftar buku yang kemungkinan cocok berdasarkan riwayat peminjaman anggota.
2. **Buku serupa.** Daftar buku yang mirip dengan satu buku, ditampilkan di halaman Detail Buku.
3. **Skenario A1 (anggota tanpa riwayat).** Anggota yang belum pernah meminjam menerima buku paling populer, karena belum ada data untuk menyusun profil minat.

## 2. Jenis dan sumber model

- **Jenis:** model buatan sendiri (custom model), tanpa model pra-latih dan tanpa layanan AI eksternal.
- **Metode:** content-based filtering. Buku diubah menjadi vektor TF-IDF, lalu kemiripan dihitung dengan cosine similarity.
- **Pustaka:** pandas untuk data, scikit-learn (`TfidfVectorizer`, `cosine_similarity`) dan numpy untuk perhitungan.
- **Alasan memilih:** data yang tersedia hanya katalog (judul, kategori) dan riwayat peminjaman. Content-based tidak membutuhkan rating dan tetap bekerja untuk buku baru. Hasilnya juga mudah dijelaskan: setiap rekomendasi dapat disertai alasan, yaitu buku yang pernah dipinjam anggota dan paling mirip.

## 3. Data

### 3.1 Katalog (`database/datasets/buku_bersih.csv`)

- Sumber: `database buku SIPUSTAKA.csv`, dibersihkan oleh `ml/buat_riwayat.py`.
- Pembersihan: baris tanpa judul dibuang, judul ganda dibuang, nilai kosong pada genre, bagian, dan penulis diisi "Unknown", teks subjek yang rusak (mojibake) diperbaiki, dan `id_buku` baru dibuat berurutan.
- Hasil: **2049 buku**, **52 kategori**.
- Kategori terbanyak: Drama (298), Crime/Thriller (215), Fantasy (172), Adventure (158), History (141), Biography & Autobiography (133), Historical Fiction (97), Poetry (90).
- Kolom: `id_buku`, `judul`, `penulis`, `kategori`, `section`, `subjects`, `times_borrowed`, `rating_angka`, `year_published`.

### 3.2 Riwayat peminjaman (`database/datasets/riwayat_peminjaman.csv`)

**Riwayat ini data simulasi, bukan catatan peminjaman asli.** Dibuat oleh `ml/buat_riwayat.py` (seed acak 42, hasilnya dapat diulang) dari data pengunjung dengan aturan:

- `id_anggota` memakai kolom "No" pada data pengunjung.
- Jumlah peminjaman anggota memakai kolom "Pinjaman", dibatasi maksimal 15.
- 80% buku diambil dari genre favorit anggota (kolom "Gendre", dipetakan ke genre, bagian, atau subjek katalog), 20% dari seluruh katalog.
- Buku yang lebih sering dipinjam (`times_borrowed`) lebih besar peluang terpilih.
- Tanggal pinjam acak antara 2025-01-01 dan 2026-11-20.

Hasil: **5983 baris**, **469 anggota**, rata-rata **12,76 peminjaman per anggota**, rentang tanggal 2025-01-01 sampai 2026-11-20.

### 3.3 Preprocessing untuk model (`ml/data_prep.py`)

- Katalog: id ganda dibuang, judul kosong dibuang, kolom `teks` dibuat dari judul huruf kecil ditambah token kategori **dua kali**. Token kategori menghapus karakter selain huruf (misalnya `Crime/Thriller` menjadi `crimethriller`) sehingga satu genre menjadi satu kata. Penulisan dua kali membuat genre berbobot lebih besar daripada satu kata di judul.
- Riwayat: baris kosong dan duplikat (anggota dan buku yang sama) dibuang, serta buku yang tidak ada di katalog.

## 4. Cara kerja

1. **Pelatihan (`fit`).** `TfidfVectorizer` (`stop_words="english"`, `sublinear_tf=True`) dilatih pada kolom `teks` seluruh katalog, menghasilkan satu vektor per buku.
2. **Rekomendasi anggota.**
   - Ambil buku yang pernah dipinjam anggota.
   - Profil minat = rata-rata vektor TF-IDF buku-buku itu.
   - Hitung cosine similarity profil terhadap semua buku.
   - Buku yang sudah dipinjam diberi skor -1 agar tidak direkomendasikan lagi.
   - Ambil K skor tertinggi.
3. **Skenario A1.** Bila anggota tidak punya riwayat, kembalikan `buku_populer`: buku dengan `times_borrowed` tertinggi.
4. **Buku serupa.** Cosine similarity vektor satu buku terhadap semua buku, buku itu sendiri dikeluarkan, ambil K tertinggi. Bila id tidak ada di katalog, model melempar `ValueError`.
5. **Penjelasan (`ml/penjelasan.py`).** Untuk tiap buku rekomendasi dicari buku pinjaman anggota yang paling mirip (ditampilkan sebagai "Direkomendasikan karena kamu meminjam ..."). Fungsi `minat_utama` mengambil kategori yang paling sering dipinjam.

## 5. Cara pakai

```python
from ml.views import get_service          # model dimuat sekali, saat pertama dipakai

svc = get_service()
svc.rekomendasi(id_anggota, n=5)          # DataFrame: id_buku, judul, kategori, skor
svc.buku_serupa(id_buku, n=4)             # DataFrame: id_buku, judul, kategori, skor
svc.buku_populer(n=5)                     # buku terpopuler (skenario A1)
```

Pemanggilan di aplikasi:

- **Halaman Rekomendasi** (`rekomendasi_buku` di `backend/katalog/views.py`): `rekomendasi`, `tambah_alasan`, dan `minat_utama`. Kecocokan ditampilkan sebagai skor x 100, hanya untuk anggota yang punya riwayat.
- **Detail Buku** ("Buku serupa", `backend/ml/serupa.py`): `buku_serupa`, digabung dengan data `Buku` di database (penulis dan ketersediaan). Buku dengan skor 0 tidak ditampilkan. Bila model gagal, bagian ini disembunyikan dan halaman tetap tampil.
- **Pengaturan:** jumlah rekomendasi diambil dari `KonfigurasiSistem.jumlah_rekomendasi`.

## 6. Hasil uji

### 6.1 Evaluasi model (`ml/evaluate.py`, Precision@K)

**Cara uji.** Anggota dengan riwayat minimal 4 buku dipilih (JUMLAH_UJI anggota). Untuk tiap anggota, 2 peminjaman terakhir (berdasarkan tanggal) disimpan sebagai data uji. Model dilatih tanpa data uji itu, lalu K rekomendasi teratas dibandingkan dengan data uji.

**Dua ukuran:**

- **Tepat (buku):** jumlah rekomendasi yang sama persis dengan buku data uji, dibagi K. Ukuran ketat.
- **Genre:** jumlah rekomendasi yang kategorinya sama dengan kategori salah satu buku data uji, dibagi K.

**Pembanding (baseline):** buku paling populer yang belum dipinjam anggota.

| K | Tepat (model) | Tepat (populer) | Genre (model) | Genre (populer) |
|---|---------------|-----------------|---------------|-----------------|
| 3 | 0,017 | 0,000 | 0,747 | 0,023 |
| 5 | 0,017 | 0,000 | 0,751 | 0,071 |
| 10 | 0,016 | 0,003 | 0,753 | 0,087 |

**Pembacaan hasil.**

- Pada ukuran genre, model sekitar 0,75 dan baseline hanya 0,02 sampai 0,09. Rekomendasi model sangat konsisten dengan kategori yang dipinjam anggota.
- Pada ukuran buku tepat, nilai model kecil (sekitar 0,017) tetapi tetap di atas baseline. Nilai kecil wajar: katalog berisi 2049 buku, tiap anggota hanya punya 2 buku uji, dan riwayat bersifat simulasi.
- Hasil ini tidak boleh dibaca sebagai bukti performa pada pengguna nyata. Lihat bagian 7.

### 6.2 Pengujian perangkat lunak

- **FR009 (rekomendasi):** 25 tes lulus (unit, black-box API, dan black-box halaman). Rinciannya ada di `tests/` dan `docs/pengujian/`.
- **Buku serupa di Detail Buku:** 8 tes lulus (`docs/pengujian/pengujian_buku_serupa.md`).

## 7. Keterbatasan

1. **Riwayat simulasi.** 80% peminjaman dibangkitkan dari genre favorit anggota. Karena model juga memberi bobot besar pada genre (token kategori ditulis dua kali), tingginya ketepatan genre sebagian merupakan akibat cara data dibuat. Hasil pada data peminjaman nyata kemungkinan lebih rendah, dan perlu dievaluasi ulang setelah riwayat asli terkumpul.
2. **Fitur teks terbatas.** Model hanya memakai judul dan kategori. Deskripsi, subjek, penulis, dan rating belum dipakai.
3. **Stop word bahasa Inggris.** Katalog berisi judul bahasa Inggris, jadi pengaturan ini sesuai. Bila katalog diisi judul berbahasa Indonesia, kata umum tidak akan tersaring.
4. **Cold start.** Anggota tanpa riwayat hanya mendapat buku populer, tanpa personalisasi.
5. **Hanya kemiripan konten.** Model tidak memakai pola anggota lain (collaborative filtering), sehingga cenderung merekomendasikan buku yang mirip dengan yang sudah dipinjam dan kurang beragam.
6. **Evaluasi offline.** Pengukuran memakai Precision@K pada data uji, belum diuji pada pengguna nyata.