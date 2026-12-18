# SIPUSTAKA

**Sistem Informasi Perpustakaan Kampus Berbasis Rekomendasi Buku**

Tugas Besar Mata Kuliah Rekayasa Perangkat Lunak
Dosen Pengampu: Bapak Muhammad Soleh, S.Kom., M.T.
Program Studi Sains Data, Fakultas Sains dan Teknologi
UIN K.H. Abdurrahman Wahid Pekalongan, 2026

## Deskripsi

SIPUSTAKA adalah sistem informasi perpustakaan kampus yang mengintegrasikan pengelolaan data buku, anggota, peminjaman, pengembalian, reservasi, denda, serta laporan dan statistik. Sistem juga memanfaatkan riwayat peminjaman dan aktivitas anggota untuk memberikan rekomendasi buku.

## Anggota Kelompok 6 (Kelas A)

| Nama | NIM | Peran Utama |
|---|---|---|
| Nabil Surya Al Hakim | 60124044 | UI/UX, repo, Login, Cari Buku |
| Devita Rizqi Maulida | 60124007 | Database, Kelola Buku, Kelola Anggota, Laporan |
| Amalia Putri Setya Aryana | 60124040 | Peminjaman, Pengembalian, Denda |
| Nirma Ayu Suryaningtyas | 60124017 | Reservasi, Model Rekomendasi |

## Aktor Sistem

Anggota (Mahasiswa/Dosen), Pustakawan, Administrator, Kepala Perpustakaan, dan Layanan Notifikasi.

## Fitur Utama

| Kode | Fitur |
|---|---|
| FR001 | Autentikasi pengguna dan hak akses |
| FR002 | Pengelolaan data buku |
| FR003 | Pencarian dan informasi ketersediaan buku |
| FR004 | Pengelolaan data anggota |
| FR005 | Peminjaman buku |
| FR006 | Pengembalian buku |
| FR007 | Reservasi buku |
| FR008 | Pengelolaan denda |
| FR009 | Rekomendasi buku |
| FR010 | Laporan dan statistik perpustakaan |

Anggota dapat mengajukan peminjaman dari detail buku yang tersedia. Pustakawan
mengonfirmasi permintaan di menu **Transaksi** setelah buku diserahkan; jumlah
stok dan tanggal jatuh tempo baru diperbarui saat konfirmasi. Anggota dapat
memantau atau membatalkan permintaan yang masih menunggu di **Pinjaman Saya**.
Peminjaman yang belum jatuh tempo dapat diperpanjang satu kali selama 7 hari,
selama tidak ada denda anggota yang belum lunas dan tidak ada reservasi aktif
untuk buku tersebut. Pustakawan atau administrator mencatat pelunasan denda
secara manual setelah menerima pembayaran penuh; aplikasi tidak memproses
pembayaran melalui payment gateway.

### Pengujian Peminjaman, Pengembalian, dan Denda

Jalankan pengujian terkait dari root repository:

```powershell
pytest -v --ds=sipustaka_project.test_settings tests/test_fr006_fr008_pengembalian_denda.py
python manage.py test katalog.tests_reservasi --settings=sipustaka_project.test_settings -v 2
```

## Tech Stack

- **Backend:** Python, Django
- **Database:** MySQL
- **Model rekomendasi:** pandas, scikit-learn
- **Frontend:** Template Django, Bootstrap 5
- **Desain:** Figma
- **Versi kode:** Git dan GitHub

## Struktur Folder

```
Sipustaka/
├── backend/    project Django, katalog, dan model rekomendasi
├── frontend/   template dan aset statis
├── database/   dataset dan dokumentasi database
├── legacy/     proyek SQLite lama, dipertahankan untuk kompatibilitas
├── design/     aset dan export desain Figma
├── docs/       diagram dan laporan
├── tests/      pengujian
├── manage.py   entry point Django
└── README.md
```

## Cara Menjalankan

Pasang dependensi dari root repo, siapkan MySQL, lalu jalankan migrasi dan impor:

```powershell
pip install -r requirements.txt
python manage.py migrate
python manage.py import_library_data
python manage.py runserver
```

Pastikan MySQL yang dikonfigurasi di `backend/sipustaka_project/settings.py` sudah aktif.
Perintah impor aman dijalankan ulang: katalog, pengunjung, dan riwayat yang
sudah dimasukkan akan diperbarui tanpa membuat duplikat. Baris katalog tanpa
judul dilewati. Riwayat yang diimpor adalah data simulasi; riwayat tersebut
disimpan terpisah dari transaksi peminjaman aktif.

Dataset CSV tersimpan di `database/datasets/`. Template dan aset UI tersimpan
di `frontend/`; proyek SQLite sebelumnya beserta database lokalnya tetap ada di
`legacy/app/` dan tidak digunakan oleh entry point utama.

### Deployment Railway

`railway.json` menjalankan migrasi sebelum deploy dan memakai Gunicorn serta
WhiteNoise untuk menyajikan aplikasi dan aset statis. Tambahkan layanan MySQL
di project Railway, lalu hubungkan variabel layanan aplikasi:

- `DB_NAME` ke `MYSQLDATABASE`
- `DB_USER` ke `MYSQLUSER`
- `DB_PASSWORD` ke `MYSQLPASSWORD`
- `DB_HOST` ke `MYSQLHOST`
- `DB_PORT` ke `MYSQLPORT`

Variabel `DB_*` akan diprioritaskan; jika tidak ada, Django membaca nama
variabel `MYSQL*` Railway. Atur juga `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`,
`DJANGO_ALLOWED_HOSTS` ke domain aplikasi, dan `DJANGO_CSRF_TRUSTED_ORIGINS`
ke origin HTTPS aplikasi. Jangan simpan nilai rahasia di Git.

Setelah deploy pertama, jalankan impor dataset satu kali dari container layanan
aplikasi: `railway ssh --service <nama-layanan-aplikasi> -- ./.venv/bin/python manage.py import_library_data`.
Impor CSV tidak membuat akun login. Untuk membuat akun awal, isi secret
`SIPUSTAKA_BOOTSTRAP_ADMIN_PASSWORD`, `SIPUSTAKA_BOOTSTRAP_HEAD_PASSWORD`,
`SIPUSTAKA_BOOTSTRAP_LIBRARIAN_PASSWORD`, `SIPUSTAKA_BOOTSTRAP_NABIL_PASSWORD`,
dan `SIPUSTAKA_BOOTSTRAP_ALIA_PASSWORD` dengan sandi kuat yang berbeda. Lalu
jalankan `railway ssh --service <nama-layanan-aplikasi> -- ./.venv/bin/python manage.py bootstrap_initial_accounts`.
Perintah hanya membuat akun yang belum ada dan tidak mengganti sandi akun
yang sudah ada. Hapus secret bootstrap dari Railway setelah akun berhasil
dibuat. Semua pengguna sebaiknya membuka URL aplikasi Railway; jangan bagikan
kredensial database produksi ke laptop anggota tim.

Reset kata sandi anggota mengirim tautan sekali pakai melalui email. Untuk
deployment Railway, backend SMTP dipilih secara default. Konfigurasikan
`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
`EMAIL_USE_TLS` atau `EMAIL_USE_SSL`, dan `DEFAULT_FROM_EMAIL` sebagai Railway
Variables; `DEFAULT_FROM_EMAIL` sebaiknya cocok dengan akun/pengirim SMTP.
Backend console hanya untuk pengembangan lokal dan tidak akan dianggap sebagai
pengiriman berhasil di produksi. Jika SMTP belum tersedia atau gagal, permintaan
tetap berstatus menunggu dan kesalahan dicatat. Email yang diterima server SMTP
masih dapat masuk ke Spam atau Promosi. Pengembangan lokal secara default
menggunakan backend console sehingga tautan reset terlihat di terminal. Admin
juga dapat mengirim sandi sementara ke anggota aktif; anggota wajib menggantinya
sebelum dapat membuka halaman aplikasi lainnya.

## Aturan Kerja Tim

- Branch `main` hanya untuk kode yang stabil, jangan push langsung.
- Buat branch per fitur, contoh: `fitur/login`, `fitur/cari-buku`, `fitur/peminjaman`.
- Format commit: `feat:` fitur baru, `fix:` perbaikan, `docs:` dokumentasi, `chore:` lainnya.
- Sebelum mulai kerja jalankan `git pull origin main`.
- Setiap perubahan masuk lewat Pull Request dan dicek minimal satu anggota lain.
- Jangan upload file `.env` atau password database.