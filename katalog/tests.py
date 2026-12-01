from django.test import TestCase, Client
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from katalog.models import Buku, Anggota

class BaseSipustakaTest(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS `buku` (
                  `id_buku` integer PRIMARY KEY AUTO_INCREMENT,
                  `kode_buku` varchar(50) UNIQUE,
                  `isbn` varchar(20) UNIQUE,
                  `judul` varchar(255) NOT NULL,
                  `penulis` varchar(255),
                  `kategori` varchar(100),
                  `section` varchar(100),
                  `lokasi_rak` varchar(100),
                  `subjects` text,
                  `deskripsi` text,
                  `thumbnail` varchar(255),
                  `times_borrowed` integer DEFAULT 0,
                  `rating_angka` float,
                  `year_published` varchar(10),
                  `jumlah_total` integer DEFAULT 5,
                  `jumlah_tersedia` integer DEFAULT 5
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS `anggota` (
                  `id_anggota` integer PRIMARY KEY AUTO_INCREMENT,
                  `id_user` integer UNIQUE,
                  `kode_anggota` varchar(50) UNIQUE NOT NULL,
                  `nama` varchar(255) NOT NULL,
                  `jenis_anggota` varchar(50),
                  `prodi_unit` varchar(100),
                  `jenis_kelamin` varchar(20),
                  `genre_favorit` varchar(255),
                  `email` varchar(255),
                  `no_hp` varchar(20),
                  `status_aktif` integer DEFAULT 1
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS `peminjaman` (
                  `id_peminjaman` integer PRIMARY KEY AUTO_INCREMENT,
                  `kode_transaksi` varchar(50) UNIQUE,
                  `id_anggota` integer,
                  `id_buku` integer,
                  `id_petugas` integer,
                  `tanggal_pinjam` date,
                  `tanggal_jatuh_tempo` date,
                  `tanggal_kembali` date,
                  `jumlah_perpanjangan` integer DEFAULT 0,
                  `status_transaksi` varchar(50),
                  `denda` integer DEFAULT 0
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS `denda` (
                  `id_denda` integer PRIMARY KEY AUTO_INCREMENT,
                  `id_peminjaman` integer UNIQUE,
                  `hari_terlambat` integer,
                  `nominal_denda` integer,
                  `status_bayar` varchar(50),
                  `tanggal_bayar` date
                );
            """)

    def setUp(self):
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM denda;")
            cursor.execute("DELETE FROM peminjaman;")
            cursor.execute("DELETE FROM buku;")
            cursor.execute("DELETE FROM anggota;")
        self.client = Client()


# ==========================================
# UNIT TEST FR002: KELOLA DATA BUKU
# ==========================================
class FR002KelolaBukuTest(BaseSipustakaTest):
    def setUp(self):
        super().setUp()
        self.buku = Buku.objects.create(
            kode_buku="RPL-001",
            judul="Rekayasa Perangkat Lunak Modern",
            penulis="Ian Sommerville",
            kategori="Teknologi",
            jumlah_total=5,
            jumlah_tersedia=5
        )

    def test_fr002_tambah_buku_valid(self):
        jumlah_awal = Buku.objects.count()
        Buku.objects.create(
            kode_buku="BD-002",
            judul="Basis Data Lanjut",
            penulis="Ramez Elmasri",
            jumlah_total=3,
            jumlah_tersedia=3
        )
        self.assertEqual(Buku.objects.count(), jumlah_awal + 1)

    def test_fr002_impor_csv_buku(self):
        csv_content = b"kode_buku,judul,penulis,kategori,jumlah_total\nAI-003,Kecerdasan Buatan,Stuart Russell,Sains,4"
        file_csv = SimpleUploadedFile("test_buku.csv", csv_content, content_type="text/csv")
        response = self.client.post(reverse('impor_buku_csv'), {'file_csv': file_csv})
        self.assertIn(response.status_code, [200, 302])


# ==========================================
# UNIT TEST FR004: KELOLA DATA ANGGOTA
# ==========================================
class FR004KelolaAnggotaTest(BaseSipustakaTest):
    def setUp(self):
        super().setUp()
        self.anggota = Anggota.objects.create(
            kode_anggota="2311001",
            nama="Devita Rizqi Maulida",
            jenis_anggota="Mahasiswa",
            prodi_unit="Informatika",
            status_aktif=1
        )

    def test_fr004_ubah_status_anggota(self):
        self.anggota.status_aktif = 0
        self.anggota.save()
        anggota_db = Anggota.objects.get(kode_anggota="2311001")
        self.assertEqual(anggota_db.status_aktif, 0)


# ==========================================
# UNIT TEST FR010: LAPORAN & STATISTIK
# ==========================================
class FR010LaporanStatistikTest(BaseSipustakaTest):
    def test_fr010_akses_dashboard_laporan(self):
        response = self.client.get(reverse('dashboard_laporan'))
        self.assertEqual(response.status_code, 200)