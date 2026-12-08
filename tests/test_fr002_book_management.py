from datetime import timedelta

from django.contrib.auth.hashers import check_password
from django.db import connection
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from katalog.models import (
    Anggota,
    Buku,
    KonfigurasiSistem,
    LogAktivitas,
    PasswordResetRequest,
    Peminjaman,
    PermintaanPeminjaman,
    Reservasi,
    Users,
)


class BookAndMemberManagementTests(TransactionTestCase):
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
        LogAktivitas.objects.all().delete()
        KonfigurasiSistem.objects.all().delete()
        PermintaanPeminjaman.objects.all().delete()
        Reservasi.objects.all().delete()
        PasswordResetRequest.objects.all().delete()
        Peminjaman.objects.all().delete()
        Anggota.objects.all().delete()
        Users.objects.all().delete()
        Buku.objects.all().delete()
        self.staff = Users.objects.create_user(
            username='pustakawan-ui',
            password='SandiAman-123',
            role='pustakawan',
        )
        self.client.force_login(
            self.staff,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

    def test_book_management_page_renders_actions_and_existing_books(self):
        Buku.objects.create(
            judul='Buku Uji Katalog',
            penulis='Penulis Uji',
            kategori='Sains',
            jumlah_tersedia=2,
            jumlah_total=3,
        )

        response = self.client.get(reverse('kelola_buku'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Buku Uji Katalog')
        self.assertContains(response, 'Tambah Buku')
        self.assertContains(response, 'Impor CSV')

    def test_book_create_persists_catalogue_fields(self):
        response = self.client.post(reverse('tambah_buku'), {
            'judul': 'Buku Baru',
            'penulis': 'Penulis Baru',
            'kategori': 'Sains',
            'jumlah_total': '4',
            'deskripsi': 'Deskripsi singkat',
            'thumbnail': 'covers/buku-baru.jpg',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        buku = Buku.objects.get(judul='Buku Baru')
        self.assertEqual(buku.jumlah_tersedia, 4)
        self.assertEqual(buku.deskripsi, 'Deskripsi singkat')
        self.assertEqual(buku.thumbnail, 'covers/buku-baru.jpg')

    def test_new_member_password_is_hashed_and_not_shown_back_to_staff(self):
        password = 'Password-Awal-456'
        response = self.client.post(reverse('tambah_anggota'), {
            'kode_anggota': 'NIM-NEW',
            'nama': 'Anggota Baru',
            'jenis_anggota': 'Mahasiswa',
            'password': password,
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, password)
        member_user = Users.objects.get(username='NIM-NEW')
        self.assertNotEqual(member_user.password, password)
        self.assertTrue(check_password(password, member_user.password))
        self.assertTrue(Anggota.objects.filter(id_user=member_user).exists())

    def create_member(self, code='NIM-LOAN'):
        user = Users.objects.create_user(
            username=code,
            password='SandiAman-123',
            role='anggota',
        )
        return Anggota.objects.create(
            id_user=user,
            kode_anggota=code,
            nama='Anggota Transaksi',
            status_aktif=1,
        )

    def test_borrowing_updates_available_stock(self):
        anggota = self.create_member()
        buku = Buku.objects.create(
            judul='Buku Pinjam',
            jumlah_tersedia=1,
            jumlah_total=1,
        )

        response = self.client.post(reverse('proses_peminjaman'), {
            'id_anggota': anggota.id_anggota,
            'id_buku': buku.id_buku,
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        buku.refresh_from_db()
        pinjaman = Peminjaman.objects.get(id_anggota=anggota, id_buku=buku)
        self.assertEqual(buku.jumlah_tersedia, 0)
        self.assertEqual(pinjaman.tanggal_jatuh_tempo, timezone.localdate() + timedelta(days=7))

    def test_librarian_confirmation_records_member_loan(self):
        anggota = self.create_member()
        buku = Buku.objects.create(
            judul='Buku Permintaan',
            jumlah_tersedia=1,
            jumlah_total=1,
        )
        permintaan = PermintaanPeminjaman.objects.create(id_anggota=anggota, id_buku=buku)

        response = self.client.get(reverse('kelola_transaksi'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Buku Permintaan')
        self.assertContains(response, 'Konfirmasi pinjaman')

        response = self.client.post(
            reverse('proses_permintaan_peminjaman', args=(permintaan.id_permintaan,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        permintaan.refresh_from_db()
        buku.refresh_from_db()
        self.assertEqual(permintaan.status, 'disetujui')
        self.assertEqual(Peminjaman.objects.filter(id_anggota=anggota, id_buku=buku).count(), 1)
        self.assertEqual(buku.jumlah_tersedia, 0)
        self.assertContains(response, 'berhasil dicatat')

    def test_librarian_cannot_confirm_request_if_book_is_no_longer_available(self):
        anggota = self.create_member()
        buku = Buku.objects.create(
            judul='Buku Sudah Tidak Tersedia',
            jumlah_tersedia=1,
            jumlah_total=1,
        )
        permintaan = PermintaanPeminjaman.objects.create(id_anggota=anggota, id_buku=buku)
        buku.jumlah_tersedia = 0
        buku.save(update_fields=('jumlah_tersedia',))

        response = self.client.post(
            reverse('proses_permintaan_peminjaman', args=(permintaan.id_permintaan,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        permintaan.refresh_from_db()
        self.assertEqual(permintaan.status, 'menunggu')
        self.assertFalse(Peminjaman.objects.filter(id_anggota=anggota, id_buku=buku).exists())
        self.assertContains(response, 'Buku sedang tidak tersedia untuk dipinjam.')

    def test_returning_late_book_records_fine_and_restores_stock(self):
        anggota = self.create_member()
        buku = Buku.objects.create(
            judul='Buku Terlambat',
            jumlah_tersedia=0,
            jumlah_total=1,
        )
        pinjaman = Peminjaman.objects.create(
            kode_transaksi='TRX-LATE',
            id_anggota=anggota,
            id_buku=buku,
            tanggal_pinjam=timezone.localdate() - timedelta(days=9),
            tanggal_jatuh_tempo=timezone.localdate() - timedelta(days=2),
            status_transaksi='dipinjam',
        )

        response = self.client.post(
            reverse('proses_pengembalian', args=(pinjaman.id_peminjaman,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        pinjaman.refresh_from_db()
        buku.refresh_from_db()
        self.assertEqual(pinjaman.denda, 2000)
        self.assertIsNotNone(pinjaman.tanggal_kembali)
        self.assertEqual(buku.jumlah_tersedia, 1)

    def test_return_promotes_reservation_and_reserved_member_can_borrow(self):
        anggota = self.create_member()
        buku = Buku.objects.create(
            judul='Buku Dipesan',
            jumlah_tersedia=0,
            jumlah_total=1,
        )
        pinjaman_aktif = Peminjaman.objects.create(
            kode_transaksi='TRX-RESERVE',
            id_anggota=anggota,
            id_buku=buku,
            tanggal_pinjam=timezone.localdate() - timedelta(days=2),
            tanggal_jatuh_tempo=timezone.localdate() + timedelta(days=5),
            status_transaksi='dipinjam',
        )
        reservasi = Reservasi.objects.create(id_anggota=anggota, id_buku=buku)

        self.client.post(
            reverse('proses_pengembalian', args=(pinjaman_aktif.id_peminjaman,)),
        )
        reservasi.refresh_from_db()
        buku.refresh_from_db()
        self.assertEqual(reservasi.status, 'siap_diambil')
        self.assertEqual(buku.jumlah_tersedia, 0)

        self.client.post(reverse('proses_peminjaman'), {
            'id_anggota': anggota.id_anggota,
            'id_buku': buku.id_buku,
        })
        reservasi.refresh_from_db()
        self.assertEqual(reservasi.status, 'selesai')
        self.assertEqual(
            Peminjaman.objects.filter(id_anggota=anggota, id_buku=buku).count(),
            2,
        )

    def test_user_management_is_limited_to_administrators(self):
        response = self.client.get(reverse('kelola_pengguna'))
        self.assertEqual(response.status_code, 403)

        administrator = Users.objects.create_user(
            username='administrator-ui',
            password='SandiAman-123',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        response = self.client.get(reverse('kelola_pengguna'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Kelola Pengguna')

    def test_librarian_can_view_operational_report(self):
        response = self.client.get(reverse('laporan_operasional'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Laporan Operasional')

    def test_administrator_can_view_activity_metrics(self):
        administrator = Users.objects.create_user(
            username='administrator-report',
            password='SandiAman-123',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.get(reverse('dashboard_laporan'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Aktivitas anggota')
        self.assertContains(response, 'Detail buku dilihat')

    def test_administrator_can_process_password_reset_request(self):
        administrator = Users.objects.create_user(
            username='administrator-reset',
            password='SandiAman-123',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        reset_request = PasswordResetRequest.objects.create(identifier='nim-reset')

        response = self.client.get(reverse('permintaan_reset'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'nim-reset')
        response = self.client.post(
            reverse('tandai_reset_diproses', args=(reset_request.id,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        reset_request.refresh_from_db()
        self.assertEqual(reset_request.status, 'processed')

    def test_administrator_can_save_configuration_and_review_activity_log(self):
        administrator = Users.objects.create_user(
            username='administrator-config',
            password='SandiAman-123',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        response = self.client.post(reverse('konfigurasi_sistem'), {
            'lama_pinjam_hari': '10',
            'maksimal_buku_per_anggota': '4',
            'batas_reservasi_diambil_hari': '3',
            'denda_per_hari': '1500',
            'batas_denda_per_buku': '60000',
            'pengingat_sebelum_jatuh_tempo_hari': '2',
            'jumlah_rekomendasi': '6',
            'minimal_riwayat_pinjaman': '3',
            'notifikasi_dalam_aplikasi': 'on',
            'notifikasi_reservasi': 'on',
            'populer_jika_riwayat_kurang': 'on',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Konfigurasi sistem berhasil disimpan.')
        configuration = KonfigurasiSistem.objects.get(pk=1)
        self.assertEqual(configuration.lama_pinjam_hari, 10)
        self.assertEqual(configuration.denda_per_hari, 1500)
        self.assertEqual(configuration.updated_by, administrator.username)
        self.assertTrue(LogAktivitas.objects.filter(kategori='Konfigurasi').exists())

        response = self.client.get(reverse('log_aktivitas'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Mengubah pengaturan sistem')
