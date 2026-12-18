import os
from datetime import timedelta
from io import StringIO
from smtplib import SMTPException
from unittest.mock import patch
from urllib.parse import urlparse

from django.contrib.auth.hashers import check_password
from django.core import mail
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from katalog.models import (
    Anggota,
    Buku,
    KonfigurasiSistem,
    LogAktivitas,
    NotifikasiAnggota,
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
        mail.outbox.clear()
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

    def test_new_member_password_must_pass_configured_validators(self):
        response = self.client.post(reverse('tambah_anggota'), {
            'kode_anggota': 'NIM-WEAK',
            'nama': 'Anggota Kata Sandi Lemah',
            'password': '12345678',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Users.objects.filter(username='NIM-WEAK').exists())

    def test_member_management_page_filters_members(self):
        anggota = self.create_member(code='NIM-ANGGOTA')

        response = self.client.get(reverse('kelola_anggota'), {'q': anggota.kode_anggota})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, anggota.kode_anggota)
        self.assertNotContains(response, 'NIM-OTHER')

    def test_member_can_be_updated(self):
        anggota = self.create_member(code='NIM-EDIT')

        response = self.client.post(reverse('edit_anggota', args=(anggota.id_anggota,)), {
            'nama': 'Nama Anggota Baru',
            'jenis_anggota': 'Dosen',
            'prodi_unit': 'Sains Data',
            'jenis_kelamin': 'Perempuan',
            'email': 'anggota-baru@example.test',
            'no_hp': '08123456789',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        anggota.refresh_from_db()
        self.assertEqual(anggota.nama, 'Nama Anggota Baru')
        self.assertEqual(anggota.jenis_anggota, 'Dosen')
        self.assertEqual(anggota.prodi_unit, 'Sains Data')
        self.assertEqual(anggota.email, 'anggota-baru@example.test')

    def test_member_status_can_be_deactivated_and_reactivated(self):
        anggota = self.create_member(code='NIM-STATUS')

        self.client.post(reverse('toggle_status_anggota', args=(anggota.id_anggota,)))
        anggota.refresh_from_db()
        self.assertEqual(anggota.status_aktif, 0)

        self.client.post(reverse('toggle_status_anggota', args=(anggota.id_anggota,)))
        anggota.refresh_from_db()
        self.assertEqual(anggota.status_aktif, 1)

    def test_staff_can_change_password_from_account_profile(self):
        new_password = 'KataSandi-Staf-Baru-2026!'

        response = self.client.get(reverse('profil_anggota'))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse('profil_anggota'), {
            'action': 'change_password',
            'current_password': 'SandiAman-123',
            'new_password': new_password,
            'confirm_password': new_password,
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Kata sandi berhasil diubah.')
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(new_password))

    def test_role_permissions_match_each_account_type(self):
        member = self.create_member(code='NIM-ROLE')
        accounts = {
            'anggota': member.id_user,
            'pustakawan': self.staff,
            'administrator': Users.objects.create_user(
                username='admin-role-matrix',
                password='SandiAman-123',
                role='administrator',
            ),
            'kepala_perpustakaan': Users.objects.create_user(
                username='kepala-role-matrix',
                password='SandiAman-123',
                role='kepala_perpustakaan',
            ),
        }
        access_matrix = {
            'anggota': {
                'profil_anggota': 200,
                'kelola_buku': 403,
                'kelola_anggota': 403,
                'kelola_pengguna': 403,
                'dashboard_laporan': 403,
            },
            'pustakawan': {
                'profil_anggota': 200,
                'kelola_buku': 200,
                'kelola_anggota': 200,
                'laporan_operasional': 200,
                'kelola_pengguna': 403,
                'konfigurasi_sistem': 403,
                'dashboard_laporan': 403,
            },
            'administrator': {
                'profil_anggota': 200,
                'kelola_pengguna': 200,
                'konfigurasi_sistem': 200,
                'dashboard_laporan': 200,
            },
            'kepala_perpustakaan': {
                'profil_anggota': 200,
                'dashboard_laporan': 200,
                'kelola_buku': 403,
                'kelola_pengguna': 403,
                'laporan_operasional': 403,
            },
        }

        for role, expected_access in access_matrix.items():
            self.client.force_login(
                accounts[role],
                backend='katalog.auth_backends.MemberAuthenticationBackend',
            )
            for route_name, expected_status in expected_access.items():
                with self.subTest(role=role, route=route_name):
                    response = self.client.get(reverse(route_name))
                    self.assertEqual(response.status_code, expected_status)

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

    def test_member_receives_approval_and_rejection_notifications(self):
        anggota = self.create_member(code='NIM-NOTIFICATION')
        approved_book = Buku.objects.create(
            judul='Buku Permintaan Disetujui',
            jumlah_tersedia=1,
            jumlah_total=1,
        )
        approved_request = PermintaanPeminjaman.objects.create(
            id_anggota=anggota,
            id_buku=approved_book,
        )

        self.client.post(
            reverse('proses_permintaan_peminjaman', args=(approved_request.id_permintaan,)),
        )

        approval_notice = NotifikasiAnggota.objects.get(
            id_anggota=anggota,
            judul='Permintaan peminjaman disetujui',
        )
        self.assertIn(approved_book.judul, approval_notice.pesan)
        tanggal_jatuh_tempo = timezone.localdate() + timedelta(days=7)
        self.assertIn(tanggal_jatuh_tempo.strftime('%d-%m-%Y'), approval_notice.pesan)

        rejected_book = Buku.objects.create(
            judul='Buku Permintaan Ditolak',
            jumlah_tersedia=1,
            jumlah_total=1,
        )
        rejected_request = PermintaanPeminjaman.objects.create(
            id_anggota=anggota,
            id_buku=rejected_book,
        )
        self.client.post(
            reverse('tolak_permintaan_peminjaman', args=(rejected_request.id_permintaan,)),
        )
        self.client.force_login(
            anggota.id_user,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.get(reverse('notifikasi_anggota'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Permintaan peminjaman disetujui')
        self.assertContains(response, approved_book.judul)
        self.assertContains(response, 'Permintaan peminjaman ditolak')
        self.assertContains(response, rejected_book.judul)

    def test_member_cannot_see_another_members_notifications(self):
        anggota = self.create_member(code='NIM-NOTICE-OWNER')
        other_member = self.create_member(code='NIM-NOTICE-OTHER')
        NotifikasiAnggota.objects.create(
            id_anggota=anggota,
            kategori='peminjaman',
            judul='Notifikasi khusus pemilik',
            pesan='Isi privat untuk pemilik notifikasi.',
        )
        self.client.force_login(
            other_member.id_user,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.get(reverse('notifikasi_anggota'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Notifikasi khusus pemilik')
        self.assertNotContains(response, 'Isi privat untuk pemilik notifikasi.')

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

    def test_administrator_processes_password_reset_by_sending_email_link(self):
        administrator = Users.objects.create_user(
            username='administrator-reset',
            password='SandiAman-123',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        target = Users.objects.create_user(
            username='nim-reset',
            password='Password-Lama-123!',
            role='anggota',
        )
        Anggota.objects.create(
            id_user=target,
            kode_anggota='nim-reset',
            nama='Anggota Reset',
            jenis_anggota='mahasiswa',
            email='member-reset@example.test',
            status_aktif=1,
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
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('member-reset@example.test', mail.outbox[0].to)
        self.assertIn('/reset-kata-sandi/', mail.outbox[0].body)
        reset_path = urlparse(mail.outbox[0].body.splitlines()[2]).path
        response = self.client.get(reset_path)
        self.assertContains(response, 'Atur ulang kata sandi')
        new_password = 'KataSandiBaru-Tes-2026!'
        response = self.client.post(reset_path, {
            'password1': new_password,
            'password2': new_password,
        })
        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        target.refresh_from_db()
        self.assertTrue(target.check_password(new_password))

    def test_administrator_sends_member_a_reset_link_instead_of_setting_password(self):
        administrator = Users.objects.create_user(
            username='administrator-member-reset',
            password='SandiAman-123',
            role='administrator',
        )
        target = Users.objects.create_user(
            username='nim-member-reset',
            password='Password-Lama-123!',
            role='anggota',
        )
        Anggota.objects.create(
            id_user=target,
            kode_anggota='nim-member-reset',
            nama='Anggota Reset',
            jenis_anggota='mahasiswa',
            email='member-link-reset@example.test',
            status_aktif=1,
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.get(reverse('kelola_pengguna'))
        self.assertContains(response, 'Kirim tautan reset')

        response = self.client.post(
            reverse('atur_kata_sandi_pengguna', args=(target.id_user,)),
            {
                'password1': 'SandiAdmin-Baru-2026!',
                'password2': 'SandiAdmin-Baru-2026!',
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        target.refresh_from_db()
        self.assertTrue(target.check_password('Password-Lama-123!'))
        self.assertEqual(len(mail.outbox), 0)

        response = self.client.post(
            reverse('kirim_tautan_reset_pengguna', args=(target.id_user,)),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('member-link-reset@example.test', mail.outbox[0].to)
        reset_request = PasswordResetRequest.objects.get()
        self.assertEqual(reset_request.identifier, 'member-link-reset@example.test')
        self.assertEqual(reset_request.status, 'processed')
        reset_path = urlparse(mail.outbox[0].body.splitlines()[2]).path
        response = self.client.get(reset_path)
        self.assertContains(response, 'Atur ulang kata sandi')

        new_password = 'SandiMandiri-Baru-2026!'
        response = self.client.post(reset_path, {
            'password1': new_password,
            'password2': new_password,
        })
        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        target.refresh_from_db()
        self.assertTrue(target.check_password(new_password))

    @patch(
        'katalog.views.get_random_string',
        return_value='Temporary-Only-Once-2026!',
    )
    def test_administrator_can_email_temporary_password_and_force_member_change(
        self,
        get_random_string_mock,
    ):
        administrator = Users.objects.create_user(
            username='administrator-temporary-password',
            password='SandiAman-123',
            role='administrator',
        )
        target = Users.objects.create_user(
            username='nim-temporary-password',
            password='Password-Lama-123!',
            role='anggota',
        )
        Anggota.objects.create(
            id_user=target,
            kode_anggota='nim-temporary-password',
            nama='Anggota Sandi Sementara',
            jenis_anggota='mahasiswa',
            email='member-temporary-password@example.test',
            status_aktif=1,
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.get(reverse('kelola_pengguna'))
        self.assertContains(response, 'Kirim sandi sementara')
        response = self.client.post(
            reverse('kirim_sandi_sementara_anggota', args=(target.id_user,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        get_random_string_mock.assert_called_once_with(32)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('member-temporary-password@example.test', mail.outbox[0].to)
        self.assertIn('Temporary-Only-Once-2026!', mail.outbox[0].body)
        self.assertIn('wajib mengganti sandi ini setelah masuk', mail.outbox[0].body)
        target.refresh_from_db()
        self.assertTrue(target.must_change_password)
        self.assertTrue(target.check_password('Temporary-Only-Once-2026!'))
        self.assertNotEqual(target.password, 'Temporary-Only-Once-2026!')

        self.client.post(reverse('logout'))
        response = self.client.post(reverse('login'), {
            'identifier': target.username,
            'password': 'Temporary-Only-Once-2026!',
        }, follow=True)
        self.assertContains(response, 'Sandi sementara harus diganti')
        self.assertRedirects(
            self.client.get(reverse('dashboard_anggota')),
            reverse('profil_anggota'),
        )

        new_password = 'SandiAnggotaBaru-2026!'
        response = self.client.post(reverse('profil_anggota'), {
            'action': 'change_password',
            'current_password': 'Temporary-Only-Once-2026!',
            'new_password': new_password,
            'confirm_password': new_password,
        }, follow=True)
        self.assertContains(response, 'Kata sandi berhasil diubah')
        target.refresh_from_db()
        self.assertFalse(target.must_change_password)
        self.assertTrue(target.check_password(new_password))
        self.assertEqual(self.client.get(reverse('dashboard_anggota')).status_code, 200)

    @override_settings(
        DEBUG=True,
        RAILWAY_DEPLOYMENT=False,
        EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend',
    )
    @patch('katalog.views.send_mail', return_value=1)
    def test_console_email_backend_warns_message_is_not_sent_to_inbox(self, send_mail_mock):
        administrator = Users.objects.create_user(
            username='administrator-console-email',
            password='SandiAman-123',
            role='administrator',
        )
        target = Users.objects.create_user(
            username='nim-console-email',
            password='Password-Lama-123!',
            role='anggota',
        )
        Anggota.objects.create(
            id_user=target,
            kode_anggota='nim-console-email',
            nama='Anggota Email Lokal',
            jenis_anggota='mahasiswa',
            email='member-console-email@example.test',
            status_aktif=1,
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.post(
            reverse('kirim_sandi_sementara_anggota', args=(target.id_user,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'tidak dikirim ke Inbox')
        self.assertContains(response, 'dicetak di terminal yang menjalankan server lokal')
        send_mail_mock.assert_called_once()

    @patch('katalog.views.send_mail', side_effect=SMTPException('SMTP unavailable'))
    def test_gagal_mengirim_sandi_sementara_tidak_mengubah_sandi_lama(self, send_mail_mock):
        administrator = Users.objects.create_user(
            username='administrator-failed-temporary-password',
            password='SandiAman-123',
            role='administrator',
        )
        target = Users.objects.create_user(
            username='nim-failed-temporary-password',
            password='Password-Lama-123!',
            role='anggota',
        )
        Anggota.objects.create(
            id_user=target,
            kode_anggota='nim-failed-temporary-password',
            nama='Anggota Email Gagal',
            jenis_anggota='mahasiswa',
            email='member-email-failed@example.test',
            status_aktif=1,
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        with self.assertLogs('katalog.views', level='ERROR'):
            response = self.client.post(
                reverse('kirim_sandi_sementara_anggota', args=(target.id_user,)),
                follow=True,
            )

        self.assertTrue(send_mail_mock.called)
        self.assertContains(response, 'Sandi anggota tidak diubah')
        target.refresh_from_db()
        self.assertTrue(target.check_password('Password-Lama-123!'))
        self.assertFalse(target.must_change_password)

    def test_bootstrap_initial_accounts_create_missing_accounts_without_leaking_passwords(self):
        passwords = {
            'SIPUSTAKA_BOOTSTRAP_ADMIN_PASSWORD': 'Violet!Orbit-7392-Pine',
            'SIPUSTAKA_BOOTSTRAP_HEAD_PASSWORD': 'Mango!Cobalt-582-Spark',
            'SIPUSTAKA_BOOTSTRAP_LIBRARIAN_PASSWORD': 'Quartz!River-317-Pine',
            'SIPUSTAKA_BOOTSTRAP_NABIL_PASSWORD': 'Nimbus!Falcon-824-Teal',
            'SIPUSTAKA_BOOTSTRAP_ALIA_PASSWORD': 'Cedar!Comet-591-Blue',
        }
        accounts = (
            ('admin', 'administrator', passwords['SIPUSTAKA_BOOTSTRAP_ADMIN_PASSWORD']),
            ('kepala_perpus', 'kepala_perpustakaan', passwords['SIPUSTAKA_BOOTSTRAP_HEAD_PASSWORD']),
            ('pustakawan', 'pustakawan', passwords['SIPUSTAKA_BOOTSTRAP_LIBRARIAN_PASSWORD']),
            ('nabil', 'anggota', passwords['SIPUSTAKA_BOOTSTRAP_NABIL_PASSWORD']),
            ('alia', 'anggota', passwords['SIPUSTAKA_BOOTSTRAP_ALIA_PASSWORD']),
        )
        output = StringIO()

        with patch.dict(os.environ, passwords, clear=False):
            call_command('bootstrap_initial_accounts', stdout=output)
            for variable in passwords:
                os.environ.pop(variable, None)
            call_command('bootstrap_initial_accounts', stdout=StringIO())

        self.assertNotIn('Violet!Orbit-7392-Pine', output.getvalue())
        for username, role, password in accounts:
            user = Users.objects.get(username=username)
            self.assertEqual(user.role, role)
            self.assertTrue(check_password(password, user.password))
            self.assertNotEqual(password, user.password)
        for username in ('nabil', 'alia'):
            self.assertTrue(
                Anggota.objects.filter(id_user__username=username, status_aktif=1).exists()
            )

    def test_bootstrap_initial_accounts_requires_secret_for_missing_users(self):
        with self.assertRaises(CommandError):
            call_command('bootstrap_initial_accounts', stdout=StringIO())

        self.assertFalse(Users.objects.filter(username='admin').exists())

    def test_administrator_can_manually_reset_password_when_member_has_no_email(self):
        administrator = Users.objects.create_user(
            username='administrator-manual-reset',
            password='SandiAman-123',
            role='administrator',
        )
        target = Users.objects.create_user(
            username='nim-manual-reset',
            password='Password-Lama-123!',
            role='anggota',
        )
        Anggota.objects.create(
            id_user=target,
            kode_anggota='nim-manual-reset',
            nama='Anggota Tanpa Email',
            jenis_anggota='mahasiswa',
            email='',
            status_aktif=1,
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        reset_request = PasswordResetRequest.objects.create(identifier='nim-manual-reset')

        response = self.client.post(
            reverse('tandai_reset_diproses', args=(reset_request.id,)),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        reset_request.refresh_from_db()
        self.assertEqual(reset_request.status, 'pending')

        new_password = 'SandiSementara-Baru-2026!'
        response = self.client.post(
            reverse('reset_password_request_manual', args=(reset_request.id,)),
            {'password1': new_password, 'password2': new_password},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        target.refresh_from_db()
        reset_request.refresh_from_db()
        self.assertTrue(target.check_password(new_password))
        self.assertNotEqual(target.password, new_password)
        self.assertTrue(target.must_change_password)
        self.assertEqual(reset_request.status, 'processed')

    def test_administrator_links_imported_visitor_and_closes_duplicate_requests(self):
        administrator = Users.objects.create_user(
            username='administrator-visitor-reset',
            password='SandiAman-123',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        visitor = Anggota.objects.create(
            kode_anggota='DATA-M-0499',
            nama='Laras Saputra',
            jenis_anggota='Pengunjung',
            email='',
            status_aktif=1,
        )
        older_request = PasswordResetRequest.objects.create(identifier='Laras Saputra')
        reset_request = PasswordResetRequest.objects.create(identifier='laras saputra')
        new_password = 'SandiSementara-Laras-2026!'

        response = self.client.post(
            reverse('reset_password_request_manual', args=(reset_request.id,)),
            {'password1': new_password, 'password2': new_password},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        visitor.refresh_from_db()
        older_request.refresh_from_db()
        reset_request.refresh_from_db()
        self.assertIsNotNone(visitor.id_user)
        self.assertEqual(visitor.id_user.username, 'DATA-M-0499')
        self.assertTrue(visitor.id_user.check_password(new_password))
        self.assertTrue(visitor.id_user.must_change_password)
        self.assertEqual(older_request.status, 'processed')
        self.assertEqual(reset_request.status, 'processed')

    def test_administrator_can_set_another_users_password_securely(self):
        administrator = Users.objects.create_user(
            username='administrator-set-password',
            password='SandiAman-123',
            role='administrator',
        )
        target = Users.objects.create_user(
            username='target-set-password',
            password='Password-Lama-123!',
            role='pustakawan',
        )
        new_password = 'Password-Baru-Aman-2026!'
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.post(
            reverse('atur_kata_sandi_pengguna', args=(target.id_user,)),
            {'password1': new_password, 'password2': new_password},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        target.refresh_from_db()
        self.assertTrue(target.check_password(new_password))
        self.assertNotEqual(target.password, new_password)

    def test_password_reset_by_admin_rejects_weak_password_and_non_admin(self):
        target = Users.objects.create_user(
            username='target-weak-password',
            password='Password-Lama-123!',
            role='pustakawan',
        )
        response = self.client.post(
            reverse('atur_kata_sandi_pengguna', args=(target.id_user,)),
            {'password1': '12345678', 'password2': '12345678'},
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(target.check_password('Password-Lama-123!'))

        administrator = Users.objects.create_user(
            username='administrator-weak-password',
            password='SandiAman-123',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        response = self.client.post(
            reverse('atur_kata_sandi_pengguna', args=(target.id_user,)),
            {'password1': '12345678', 'password2': '12345678'},
        )

        self.assertRedirects(response, reverse('kelola_pengguna'), fetch_redirect_response=False)
        target.refresh_from_db()
        self.assertTrue(target.check_password('Password-Lama-123!'))

    def test_administrator_must_use_profile_to_change_own_password(self):
        administrator = Users.objects.create_user(
            username='administrator-own-password',
            password='SandiAman-123',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.post(
            reverse('atur_kata_sandi_pengguna', args=(administrator.id_user,)),
            {'password1': 'Password-Baru-Aman-2026!', 'password2': 'Password-Baru-Aman-2026!'},
        )

        self.assertRedirects(response, reverse('kelola_pengguna'), fetch_redirect_response=False)
        administrator.refresh_from_db()
        self.assertTrue(administrator.check_password('SandiAman-123'))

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
