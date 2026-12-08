from django.test import TestCase, Client
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.contrib.auth.hashers import make_password
from katalog.models import Buku, Anggota, Users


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
            cursor.execute("DELETE FROM login_attempts;")
            cursor.execute("DELETE FROM users;")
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
        self.assertEqual(response.status_code, 302)


# ==========================================
# UNIT TEST FR001: LOGIN DAN AUTENTIKASI (NABIL)
# ==========================================
class FR001LoginTest(BaseSipustakaTest):
    PASSWORD = 'Sandi123!'

    def _post_login(self, identifier, password):
        # Field form login di views.py memakai 'identifier' dan 'password'
        return self.client.post(reverse('login'), {'identifier': identifier, 'password': password})

    def _buat_user(self, username, role):
        """Buat akun di model Users milik project (bukan User bawaan Django)."""
        if hasattr(Users.objects, 'create_user'):
            return Users.objects.create_user(username=username, password=self.PASSWORD, role=role)
        u = Users(username=username, role=role)
        if hasattr(u, 'set_password'):
            u.set_password(self.PASSWORD)
        else:
            u.password_hash = make_password(self.PASSWORD)
        u.save()
        return u

    def _buat_staf(self, username, role):
        return self._buat_user(username, role)

    def _buat_anggota(self, username='60124101', status_aktif=1):
        user = self._buat_user(username, 'anggota')
        Anggota.objects.create(
            id_user=user, kode_anggota=username, nama='Anggota Uji',
            jenis_anggota='Mahasiswa', status_aktif=status_aktif
        )
        return user

    # ---------- halaman dan validasi form ----------
    def test_fr001_halaman_login_tampil(self):
        r = self.client.get(reverse('login'))
        self.assertEqual(r.status_code, 200)

    def test_fr001_kolom_kosong(self):
        r = self._post_login('', '')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    # ---------- login gagal ----------
    def test_fr001_identitas_tidak_terdaftar(self):
        r = self._post_login('tidakada', 'x')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_fr001_password_salah(self):
        self._buat_staf('rina', 'pustakawan')
        r = self._post_login('rina', 'salah')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_fr001_anggota_nonaktif_ditolak(self):
        self._buat_anggota('60124102', status_aktif=0)
        self._post_login('60124102', self.PASSWORD)
        self.assertNotIn('_auth_user_id', self.client.session)

    # ---------- login berhasil per peran ----------
    def test_fr001_login_pustakawan_valid(self):
        self._buat_staf('rina', 'pustakawan')
        r = self._post_login('rina', self.PASSWORD)
        self.assertEqual(r.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)
        self.assertNotEqual(r.url, reverse('login'))

    def test_fr001_login_administrator_valid(self):
        self._buat_staf('admin1', 'administrator')
        r = self._post_login('admin1', self.PASSWORD)
        self.assertEqual(r.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_fr001_login_kepala_valid(self):
        self._buat_staf('kepala1', 'kepala_perpustakaan')
        r = self._post_login('kepala1', self.PASSWORD)
        self.assertEqual(r.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_fr001_login_anggota_valid(self):
        self._buat_anggota('60124101')
        r = self._post_login('60124101', self.PASSWORD)
        self.assertEqual(r.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    # ---------- keamanan kata sandi ----------
    def test_fr001_password_tersimpan_hash(self):
        u = self._buat_staf('rina', 'pustakawan')
        nilai = getattr(u, 'password', None) or getattr(u, 'password_hash', '')
        self.assertTrue(nilai)
        self.assertNotEqual(nilai, self.PASSWORD)

    # ---------- hak akses berdasarkan peran ----------
    def test_fr001_akses_tanpa_login(self):
        r = self.client.get(reverse('dashboard_laporan'))
        self.assertEqual(r.status_code, 302)

    def test_fr001_anggota_tidak_boleh_buka_laporan(self):
        self._buat_anggota('60124103')
        self._post_login('60124103', self.PASSWORD)
        r = self.client.get(reverse('dashboard_laporan'))
        self.assertIn(r.status_code, (302, 403))

    def test_fr001_pustakawan_tidak_boleh_buka_laporan(self):
        self._buat_staf('rina', 'pustakawan')
        self._post_login('rina', self.PASSWORD)
        r = self.client.get(reverse('dashboard_laporan'))
        self.assertIn(r.status_code, (302, 403))

    def test_fr001_kepala_boleh_buka_laporan(self):
        self._buat_staf('kepala1', 'kepala_perpustakaan')
        self._post_login('kepala1', self.PASSWORD)
        r = self.client.get(reverse('dashboard_laporan'))
        self.assertEqual(r.status_code, 200)


# ==========================================
# UNIT TEST FR003: CARI BUKU DAN CEK KETERSEDIAAN (NABIL)
# ==========================================
class FR003CariBukuTest(BaseSipustakaTest):
    PASSWORD = 'Sandi123!'

    def setUp(self):
        super().setUp()
        self.buku_rpl = Buku.objects.create(
            kode_buku='RPL-901', judul='Rekayasa Perangkat Lunak Modern',
            penulis='Ian Sommerville', kategori='Teknologi',
            jumlah_total=3, jumlah_tersedia=2
        )
        self.buku_ml = Buku.objects.create(
            kode_buku='ML-901', judul='Pembelajaran Mesin Praktis',
            penulis='Aurelien Geron', kategori='Sains Data',
            jumlah_total=1, jumlah_tersedia=0
        )

    # ---------- helper ----------
    def _buat_user(self, username, role):
        if hasattr(Users.objects, 'create_user'):
            return Users.objects.create_user(username=username, password=self.PASSWORD, role=role)
        u = Users(username=username, role=role)
        if hasattr(u, 'set_password'):
            u.set_password(self.PASSWORD)
        else:
            u.password_hash = make_password(self.PASSWORD)
        u.save()
        return u

    def _login(self, username, password):
        return self.client.post(reverse('login'), {'identifier': username, 'password': password})

    def _login_anggota(self):
        user = self._buat_user('60124201', 'anggota')
        Anggota.objects.create(
            id_user=user, kode_anggota='60124201', nama='Anggota Uji Cari',
            jenis_anggota='Mahasiswa', status_aktif=1
        )
        self._login('60124201', self.PASSWORD)

    # ---------- akses ----------
    def test_fr003_cari_buku_tanpa_login(self):
        r = self.client.get(reverse('cari_buku'))
        self.assertEqual(r.status_code, 302)

    def test_fr003_pustakawan_tidak_boleh_cari_buku(self):
        self._buat_user('rina3', 'pustakawan')
        self._login('rina3', self.PASSWORD)
        r = self.client.get(reverse('cari_buku'))
        self.assertIn(r.status_code, (302, 403))

    def test_fr003_halaman_cari_buku_tampil(self):
        self._login_anggota()
        r = self.client.get(reverse('cari_buku'))
        self.assertEqual(r.status_code, 200)

    # ---------- pencarian ----------
    def test_fr003_cari_berdasarkan_judul(self):
        self._login_anggota()
        r = self.client.get(reverse('cari_buku'), {'q': 'Perangkat'})
        self.assertContains(r, 'Rekayasa Perangkat Lunak Modern')
        self.assertNotContains(r, 'Pembelajaran Mesin Praktis')

    def test_fr003_cari_berdasarkan_penulis(self):
        self._login_anggota()
        r = self.client.get(reverse('cari_buku'), {'q': 'Geron'})
        self.assertContains(r, 'Pembelajaran Mesin Praktis')
        self.assertNotContains(r, 'Rekayasa Perangkat Lunak Modern')

    def test_fr003_pencarian_tidak_peka_huruf_besar_kecil(self):
        self._login_anggota()
        r = self.client.get(reverse('cari_buku'), {'q': 'PERANGKAT LUNAK'})
        self.assertContains(r, 'Rekayasa Perangkat Lunak Modern')

    def test_fr003_filter_kategori(self):
        self._login_anggota()
        r = self.client.get(reverse('cari_buku'), {'kategori': 'Sains Data'})
        self.assertContains(r, 'Pembelajaran Mesin Praktis')
        self.assertNotContains(r, 'Rekayasa Perangkat Lunak Modern')

    def test_fr003_tidak_ada_hasil(self):
        self._login_anggota()
        r = self.client.get(reverse('cari_buku'), {'q': 'zzzzzzqqqq'})
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'Rekayasa Perangkat Lunak Modern')
        self.assertNotContains(r, 'Pembelajaran Mesin Praktis')

    def test_fr003_karakter_khusus_aman(self):
        self._login_anggota()
        r = self.client.get(reverse('cari_buku'), {'q': "' OR 1=1 --"})
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'Rekayasa Perangkat Lunak Modern')

    # ---------- detail buku ----------
    def test_fr003_detail_buku_tampil(self):
        self._login_anggota()
        r = self.client.get(reverse('detail_buku', args=[self.buku_rpl.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Rekayasa Perangkat Lunak Modern')

    def test_fr003_detail_buku_tidak_tersedia_tetap_tampil(self):
        self._login_anggota()
        r = self.client.get(reverse('detail_buku', args=[self.buku_ml.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Pembelajaran Mesin Praktis')

    def test_fr003_detail_buku_tidak_ada(self):
        self._login_anggota()
        r = self.client.get(reverse('detail_buku', args=[999999]))
        self.assertEqual(r.status_code, 404)