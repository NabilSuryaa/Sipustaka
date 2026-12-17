from datetime import timedelta

from django.db import connection
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from katalog.models import (
    Anggota,
    Buku,
    KonfigurasiSistem,
    NotifikasiAnggota,
    Peminjaman,
    PembayaranDenda,
    Reservasi,
    Users,
)


class PengembalianDendaTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tables_created_by_test = []
        existing_tables = set(connection.introspection.table_names())
        with connection.schema_editor() as editor:
            for model in (Buku, Users, Anggota, Peminjaman):
                if model._meta.db_table not in existing_tables:
                    editor.create_model(model)
                    cls.tables_created_by_test.append(model)
                    existing_tables.add(model._meta.db_table)

    @classmethod
    def tearDownClass(cls):
        if cls.tables_created_by_test:
            with connection.schema_editor() as editor:
                for model in reversed(cls.tables_created_by_test):
                    editor.delete_model(model)
        super().tearDownClass()

    def setUp(self):
        PembayaranDenda.objects.all().delete()
        Reservasi.objects.all().delete()
        Peminjaman.objects.all().delete()
        Anggota.objects.all().delete()
        Users.objects.all().delete()
        Buku.objects.all().delete()

        KonfigurasiSistem.objects.update_or_create(
            pk=1,
            defaults={
                'denda_per_hari': 1000,
                'batas_denda_per_buku': 50000,
                'batas_reservasi_diambil_hari': 3,
            },
        )

        self.staff = Users.objects.create_user(
            username='pustakawan-uji',
            password='SandiAman-123',
            role='pustakawan',
        )
        self.user_anggota = Users.objects.create_user(
            username='anggota-uji',
            password='SandiAman-123',
            role='anggota',
        )
        self.anggota = Anggota.objects.create(
            id_user=self.user_anggota,
            kode_anggota='NIM-UJI',
            nama='Anggota Uji',
            jenis_anggota='mahasiswa',
            email='uji@example.test',
            status_aktif=1,
        )
        self.client.force_login(self.staff)

    def buat_pinjaman(self, hari_telat=0, tersedia=1, total=3):
        buku = Buku.objects.create(
            judul='Buku Uji',
            penulis='Penulis Uji',
            jumlah_tersedia=tersedia,
            jumlah_total=total,
        )
        hari_ini = timezone.localdate()
        pinjaman = Peminjaman.objects.create(
            kode_transaksi=f'TRX-{buku.pk}',
            id_anggota=self.anggota,
            id_buku=buku,
            tanggal_pinjam=hari_ini - timedelta(days=7 + hari_telat),
            tanggal_jatuh_tempo=hari_ini - timedelta(days=hari_telat),
            status_transaksi='dipinjam',
        )
        return pinjaman, buku

    def kembalikan(self, pinjaman):
        return self.client.post(
            reverse('proses_pengembalian', args=[pinjaman.pk])
        )

    def perpanjang(self, pinjaman):
        return self.client.post(
            reverse('perpanjang_peminjaman', args=[pinjaman.pk])
        )

    def bayar_denda(self, pinjaman):
        return self.client.post(
            reverse('proses_pembayaran_denda', args=[pinjaman.pk])
        )

    def login_anggota(self):
        self.client.force_login(
            self.user_anggota,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

    def test_tepat_waktu_tanpa_denda(self):
        pinjaman, _ = self.buat_pinjaman(hari_telat=0)

        response = self.kembalikan(pinjaman)

        self.assertEqual(response.status_code, 302)
        pinjaman.refresh_from_db()
        self.assertEqual(pinjaman.status_transaksi, 'dikembalikan')
        self.assertEqual(pinjaman.tanggal_kembali, timezone.localdate())
        self.assertEqual(pinjaman.denda, 0)

    def test_terlambat_tiga_hari_didenda_tiga_ribu(self):
        pinjaman, _ = self.buat_pinjaman(hari_telat=3)

        self.kembalikan(pinjaman)

        pinjaman.refresh_from_db()
        self.assertEqual(pinjaman.denda, 3000)
        notifikasi = NotifikasiAnggota.objects.get(
            id_anggota=self.anggota,
            kategori='denda',
        )
        self.assertIn('Rp 3.000', notifikasi.pesan)

    def test_denda_tidak_melebihi_batas_per_buku(self):
        pinjaman, _ = self.buat_pinjaman(hari_telat=100)

        self.kembalikan(pinjaman)

        pinjaman.refresh_from_db()
        self.assertEqual(pinjaman.denda, 50000)

    def test_stok_bertambah_setelah_pengembalian(self):
        pinjaman, buku = self.buat_pinjaman(tersedia=1, total=3)

        self.kembalikan(pinjaman)

        buku.refresh_from_db()
        self.assertEqual(buku.jumlah_tersedia, 2)

    def test_stok_tidak_melebihi_jumlah_total(self):
        pinjaman, buku = self.buat_pinjaman(tersedia=3, total=3)

        self.kembalikan(pinjaman)

        buku.refresh_from_db()
        self.assertEqual(buku.jumlah_tersedia, 3)

    def test_pengembalian_ganda_ditolak_dan_stok_tidak_dobel(self):
        pinjaman, buku = self.buat_pinjaman(tersedia=1, total=3)

        self.kembalikan(pinjaman)
        self.kembalikan(pinjaman)

        buku.refresh_from_db()
        self.assertEqual(buku.jumlah_tersedia, 2)

    def test_reservasi_menunggu_menjadi_siap_diambil(self):
        pinjaman, buku = self.buat_pinjaman(tersedia=0, total=3)
        reservasi = Reservasi.objects.create(
            id_anggota=self.anggota,
            id_buku=buku,
            status='menunggu',
        )

        self.kembalikan(pinjaman)

        reservasi.refresh_from_db()
        buku.refresh_from_db()
        self.assertEqual(reservasi.status, 'siap_diambil')
        self.assertEqual(
            reservasi.pickup_deadline,
            timezone.localdate() + timedelta(days=3),
        )
        self.assertEqual(buku.jumlah_tersedia, 0)
        self.client.force_login(
            self.user_anggota,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        response = self.client.get(reverse('notifikasi_anggota'))
        self.assertContains(response, 'Reservasi siap diambil')
        self.assertContains(response, buku.judul)

    def test_anggota_tidak_boleh_memproses_pengembalian(self):
        pinjaman, _ = self.buat_pinjaman()
        self.client.force_login(
            self.user_anggota,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.kembalikan(pinjaman)

        self.assertIn(response.status_code, (302, 403))
        pinjaman.refresh_from_db()
        self.assertIsNone(pinjaman.tanggal_kembali)

    def test_perpanjangan_menambah_tujuh_hari_satu_kali(self):
        pinjaman, _ = self.buat_pinjaman()
        jatuh_tempo_awal = pinjaman.tanggal_jatuh_tempo
        self.login_anggota()

        response = self.perpanjang(pinjaman)

        self.assertEqual(response.status_code, 302)
        pinjaman.refresh_from_db()
        self.assertEqual(pinjaman.tanggal_jatuh_tempo, jatuh_tempo_awal + timedelta(days=7))
        self.assertEqual(pinjaman.jumlah_perpanjangan, 1)

    def test_halaman_pinjaman_menampilkan_aksi_perpanjangan_eligible(self):
        self.buat_pinjaman()
        self.login_anggota()

        response = self.client.get(reverse('pinjaman_saya'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Perpanjang 7 hari')

    def test_perpanjangan_kedua_ditolak(self):
        pinjaman, _ = self.buat_pinjaman()
        self.login_anggota()
        self.perpanjang(pinjaman)

        response = self.perpanjang(pinjaman)

        self.assertEqual(response.status_code, 302)
        pinjaman.refresh_from_db()
        self.assertEqual(pinjaman.jumlah_perpanjangan, 1)
        self.assertEqual(
            pinjaman.tanggal_jatuh_tempo,
            timezone.localdate() + timedelta(days=7),
        )

    def test_perpanjangan_ditolak_setelah_jatuh_tempo(self):
        pinjaman, _ = self.buat_pinjaman(hari_telat=1)
        jatuh_tempo_awal = pinjaman.tanggal_jatuh_tempo
        self.login_anggota()

        self.perpanjang(pinjaman)

        pinjaman.refresh_from_db()
        self.assertEqual(pinjaman.tanggal_jatuh_tempo, jatuh_tempo_awal)
        self.assertEqual(pinjaman.jumlah_perpanjangan, 0)

    def test_perpanjangan_ditolak_jika_ada_reservasi_aktif(self):
        pinjaman, buku = self.buat_pinjaman()
        Reservasi.objects.create(id_anggota=self.anggota, id_buku=buku, status='menunggu')
        self.login_anggota()

        self.perpanjang(pinjaman)

        pinjaman.refresh_from_db()
        self.assertEqual(pinjaman.jumlah_perpanjangan, 0)

    def test_perpanjangan_ditolak_jika_anggota_memiliki_denda_belum_lunas(self):
        pinjaman, _ = self.buat_pinjaman()
        buku_denda = Buku.objects.create(
            judul='Buku Denda Uji',
            penulis='Penulis Uji',
            jumlah_tersedia=1,
            jumlah_total=1,
        )
        Peminjaman.objects.create(
            kode_transaksi='TRX-DENDA-UJI',
            id_anggota=self.anggota,
            id_buku=buku_denda,
            tanggal_pinjam=timezone.localdate() - timedelta(days=10),
            tanggal_jatuh_tempo=timezone.localdate() - timedelta(days=3),
            tanggal_kembali=timezone.localdate(),
            status_transaksi='dikembalikan',
            denda=3000,
        )
        self.login_anggota()

        self.perpanjang(pinjaman)

        pinjaman.refresh_from_db()
        self.assertEqual(pinjaman.jumlah_perpanjangan, 0)

    def test_pustakawan_mencatat_pelunasan_denda_penuh(self):
        pinjaman, _ = self.buat_pinjaman(hari_telat=3)
        self.kembalikan(pinjaman)

        response = self.bayar_denda(pinjaman)

        self.assertEqual(response.status_code, 302)
        pembayaran = PembayaranDenda.objects.get(id_peminjaman=pinjaman)
        self.assertEqual(pembayaran.nominal, 3000)
        self.assertEqual(pembayaran.id_petugas, self.staff.pk)
        self.assertIsNotNone(pembayaran.tanggal_bayar)
        self.login_anggota()
        self.assertContains(
            self.client.get(reverse('pinjaman_saya')),
            'Lunas',
        )

    def test_halaman_transaksi_menampilkan_denda_belum_lunas(self):
        pinjaman, _ = self.buat_pinjaman(hari_telat=3)
        self.kembalikan(pinjaman)

        response = self.client.get(reverse('kelola_transaksi'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Denda belum lunas')
        self.assertContains(response, 'Catat lunas')

    def test_pelunasan_denda_ganda_ditolak(self):
        pinjaman, _ = self.buat_pinjaman(hari_telat=3)
        self.kembalikan(pinjaman)
        self.bayar_denda(pinjaman)

        response = self.bayar_denda(pinjaman)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(PembayaranDenda.objects.filter(id_peminjaman=pinjaman).count(), 1)

    def test_denda_nol_tidak_dapat_dilunasi(self):
        pinjaman, _ = self.buat_pinjaman()
        self.kembalikan(pinjaman)

        self.bayar_denda(pinjaman)

        self.assertFalse(PembayaranDenda.objects.filter(id_peminjaman=pinjaman).exists())

    def test_anggota_tidak_boleh_mencatat_pelunasan_denda(self):
        pinjaman, _ = self.buat_pinjaman(hari_telat=3)
        self.kembalikan(pinjaman)
        self.login_anggota()

        response = self.bayar_denda(pinjaman)

        self.assertIn(response.status_code, (302, 403))
        self.assertFalse(PembayaranDenda.objects.filter(id_peminjaman=pinjaman).exists())