from datetime import timedelta
from smtplib import SMTPException
from unittest.mock import patch
from urllib.parse import urlparse

from django.contrib.auth.hashers import make_password
from django.core import mail
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils import timezone

from katalog.models import (
    Anggota,
    Buku,
    LoginAttempt,
    Peminjaman,
    PasswordResetRequest,
    Users,
)
from katalog.tokens import password_reset_token


class LoginFlowTests(TransactionTestCase):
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
        LoginAttempt.objects.all().delete()
        PasswordResetRequest.objects.all().delete()
        Anggota.objects.all().delete()
        Users.objects.all().delete()
        self.user = Users.objects.create_user(
            username='member01',
            password='SandiAman-123',
            role='anggota',
        )
        self.member = Anggota.objects.create(
            id_user=self.user,
            kode_anggota='NIM001',
            nama='Anggota Tes',
            jenis_anggota='mahasiswa',
            email='member@example.test',
            status_aktif=1,
        )

    def test_login_sukses_dengan_nim_dan_memperbarui_login_terakhir(self):
        response = self.client.post(reverse('login'), {
            'identifier': 'NIM001',
            'password': 'SandiAman-123',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain[-1][0], reverse('dashboard_anggota'))
        self.assertContains(response, 'Dashboard Anggota')
        self.assertContains(response, 'Peran akun')
        self.assertContains(response, 'Pinjaman Saya')
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.login_terakhir)

    def test_login_hanya_meminta_username_dan_kata_sandi(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, 'Username')
        self.assertContains(response, 'Kata sandi')
        self.assertNotContains(response, 'Masuk sebagai')
        self.assertNotContains(response, 'Menu tersedia untuk peran')

    def test_halaman_login_menyediakan_tautan_daftar_dan_lupa_kata_sandi(self):
        response = self.client.get(reverse('login'))

        self.assertContains(response, reverse('daftar_anggota'))
        self.assertContains(response, reverse('password_reset_request'))

    def test_pendaftaran_membuat_akun_anggota_dan_mengamankan_kata_sandi(self):
        response = self.client.post(reverse('daftar_anggota'), {
            'username': 'anggota-baru',
            'kode_anggota': 'NIM002',
            'nama': 'Anggota Baru',
            'jenis_anggota': 'mahasiswa',
            'email': 'baru@example.test',
            'no_hp': '08123456789',
            'password1': 'SandiAnggota-Baru-123!',
            'password2': 'SandiAnggota-Baru-123!',
        })

        user = Users.objects.get(username='anggota-baru')
        member = Anggota.objects.get(id_user=user)
        self.assertRedirects(
            response,
            reverse('dashboard_anggota'),
            fetch_redirect_response=False,
        )
        self.assertEqual(user.role, 'anggota')
        self.assertTrue(user.check_password('SandiAnggota-Baru-123!'))
        self.assertNotEqual(user.password, 'SandiAnggota-Baru-123!')
        self.assertEqual(member.kode_anggota, 'NIM002')
        self.assertEqual(member.status_aktif, 1)

    def test_pendaftaran_menolak_username_atau_nim_yang_sudah_dipakai(self):
        response = self.client.post(reverse('daftar_anggota'), {
            'username': 'member01',
            'kode_anggota': 'NIM001',
            'nama': 'Duplikat',
            'jenis_anggota': 'mahasiswa',
            'email': 'duplikat@example.test',
            'password1': 'SandiAnggota-Baru-123!',
            'password2': 'SandiAnggota-Baru-123!',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Username sudah digunakan.')
        self.assertEqual(Users.objects.filter(username='member01').count(), 1)

    def test_administrator_dapat_membuat_akun_staf_yang_login_dengan_username(self):
        administrator = Users.objects.create_user(
            username='admin01',
            password='SandiAdmin-123!',
            role='administrator',
        )
        self.client.force_login(
            administrator,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        response = self.client.post(reverse('kelola_pengguna'), {
            'username': 'pustakawan01',
            'password1': 'KredensialStaf-2026!',
            'password2': 'KredensialStaf-2026!',
            'role': 'pustakawan',
        })

        self.assertRedirects(response, reverse('kelola_pengguna'), fetch_redirect_response=False)
        staff_user = Users.objects.get(username='pustakawan01')
        self.assertTrue(staff_user.check_password('KredensialStaf-2026!'))

        self.client.post(reverse('logout'))
        response = self.client.post(reverse('login'), {
            'identifier': 'pustakawan01',
            'password': 'KredensialStaf-2026!',
        }, follow=True)

        self.assertEqual(response.redirect_chain[-1][0], reverse('dashboard_pustakawan'))
        self.assertContains(response, 'Peran akun')

    def test_existing_password_hash_field_remains_compatible(self):
        stored_hash = make_password('SandiLama-123')
        user = Users.objects.create(
            username='legacy-staff',
            password_hash=stored_hash,
            role='pustakawan',
        )
        self.assertEqual(user.password, stored_hash)

    def test_login_sukses_dengan_email(self):
        response = self.client.post(reverse('login'), {
            'identifier': 'member@example.test',
            'password': 'SandiAman-123',
        })
        self.assertRedirects(response, reverse('dashboard_anggota'), fetch_redirect_response=False)

    def test_login_staf_menggunakan_username(self):
        Anggota.objects.filter(id_user=self.user).delete()
        self.user.role = 'pustakawan'
        self.user.save(update_fields=('role',))
        response = self.client.post(reverse('login'), {
            'identifier': 'member01',
            'password': 'SandiAman-123',
        })
        self.assertRedirects(response, reverse('dashboard_pustakawan'), fetch_redirect_response=False)

    def test_kata_sandi_salah_menampilkan_pesan(self):
        response = self.client.post(reverse('login'), {
            'identifier': 'NIM001',
            'password': 'salah',
        })
        self.assertContains(response, 'NIM atau kata sandi tidak cocok.')

    def test_akun_dikunci_setelah_tiga_kegagalan(self):
        for _ in range(3):
            response = self.client.post(reverse('login'), {
                'identifier': 'NIM001',
                'password': 'salah',
            })

        self.assertContains(response, 'Akun dikunci sementara')
        attempt = LoginAttempt.objects.get(user=self.user)
        self.assertEqual(attempt.failed_attempts, 3)
        self.assertIsNotNone(attempt.locked_until)
        remaining_lock = attempt.locked_until - timezone.now()
        self.assertGreater(remaining_lock, timedelta(minutes=14))
        self.assertLessEqual(remaining_lock, timedelta(minutes=15))

        response = self.client.post(reverse('login'), {
            'identifier': 'NIM001',
            'password': 'SandiAman-123',
        })
        self.assertContains(response, 'Akun dikunci sementara')

    def test_akun_nonaktif_tidak_bisa_login(self):
        self.member.status_aktif = 0
        self.member.save(update_fields=('status_aktif',))

        response = self.client.post(reverse('login'), {
            'identifier': 'NIM001',
            'password': 'SandiAman-123',
        })

        self.assertContains(response, 'Akun Anda tidak aktif')
        self.assertFalse(LoginAttempt.objects.filter(user=self.user).exists())

    def test_dashboard_role_lain_mengembalikan_403(self):
        self.client.force_login(
            self.user,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        response = self.client.get(reverse('dashboard_administrator'))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'Akses tidak tersedia', status_code=403)

    def test_logout_mengakhiri_sesi(self):
        self.client.force_login(
            self.user,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        response = self.client.get(reverse('dashboard_anggota'))
        self.assertRedirects(response, f'{reverse("login")}?next={reverse("dashboard_anggota")}')

    def test_sandi_sementara_memaksa_ganti_sebelum_akses_aplikasi(self):
        temporary_password = 'SandiSementara-Uji-2026!'
        self.user.set_password(temporary_password)
        self.user.must_change_password = True
        self.user.save(update_fields=('password', 'must_change_password'))

        response = self.client.post(reverse('login'), {
            'identifier': 'NIM001',
            'password': temporary_password,
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sandi sementara harus diganti')
        self.assertRedirects(
            self.client.get(reverse('dashboard_anggota')),
            reverse('profil_anggota'),
        )

        new_password = 'SandiBaru-Anggota-2026!'
        response = self.client.post(reverse('profil_anggota'), {
            'action': 'change_password',
            'current_password': temporary_password,
            'new_password': new_password,
            'confirm_password': new_password,
        }, follow=True)
        self.assertContains(response, 'Kata sandi berhasil diubah')
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)
        self.assertTrue(self.user.check_password(new_password))
        self.assertEqual(self.client.get(reverse('dashboard_anggota')).status_code, 200)

    def test_password_reset_hanya_meminta_email_mengirim_tautan_dan_mengubah_sandi(self):
        self.user.must_change_password = True
        self.user.save(update_fields=('must_change_password',))
        response = self.client.post(reverse('password_reset_request'), {
            'email': 'member@example.test',
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Jika email terdaftar pada akun anggota aktif')
        reset_request = PasswordResetRequest.objects.get()
        self.assertEqual(reset_request.identifier, 'member@example.test')
        self.assertEqual(reset_request.status, 'processed')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('member@example.test', mail.outbox[0].to)
        reset_path = urlparse(mail.outbox[0].body.splitlines()[2]).path

        response = self.client.get(reset_path)
        self.assertContains(response, 'Atur ulang kata sandi')
        new_password = 'KataSandiBaru-Tes-2026!'
        response = self.client.post(reset_path, {
            'password1': new_password,
            'password2': new_password,
        })

        self.assertRedirects(response, reverse('login'), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertFalse(self.user.must_change_password)
        self.assertEqual(self.client.get(reset_path).status_code, 400)

    def test_password_reset_akun_tidak_dikenal_tidak_mengirim_email(self):
        response = self.client.post(reverse('password_reset_request'), {
            'email': 'tidak-ada@example.test',
        }, follow=True)

        self.assertContains(response, 'Jika email terdaftar pada akun anggota aktif')
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(PasswordResetRequest.objects.count(), 0)

    @patch('katalog.views.send_mail', side_effect=SMTPException('SMTP unavailable'))
    def test_password_reset_email_gagal_dan_tercatat_menunggu_admin(self, send_mail_mock):
        with self.assertLogs('katalog.views', level='ERROR'):
            response = self.client.post(reverse('password_reset_request'), {
                'email': 'member@example.test',
            }, follow=True)

        self.assertTrue(send_mail_mock.called)
        self.assertContains(response, 'Tautan reset belum dapat dikirim')
        self.assertEqual(PasswordResetRequest.objects.get().status, 'pending')

    @override_settings(
        DEBUG=True,
        RAILWAY_DEPLOYMENT=True,
        EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend',
    )
    def test_password_reset_console_backend_tidak_dianggap_terkirim_di_railway(self):
        with self.assertLogs('katalog.views', level='ERROR'):
            response = self.client.post(reverse('password_reset_request'), {
                'email': 'member@example.test',
            }, follow=True)

        self.assertContains(response, 'Tautan reset belum dapat dikirim')
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(PasswordResetRequest.objects.get().status, 'pending')

    def test_akun_impor_tanpa_pengguna_tertaut_tidak_mendapatkan_login(self):
        Anggota.objects.create(
            kode_anggota='IMPOR001',
            nama='Anggota Impor',
            jenis_anggota='mahasiswa',
            email='',
            status_aktif=1,
        )

        response = self.client.post(reverse('password_reset_request'), {
            'email': 'IMPOR001',
        })

        self.assertTrue(response.context['form'].has_error('email'))
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(PasswordResetRequest.objects.count(), 0)
        self.assertIsNone(Anggota.objects.get(kode_anggota='IMPOR001').id_user)

    def test_token_reset_kedaluwarsa_ditolak(self):
        uidb64 = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = password_reset_token.make_token(self.user)
        reset_path = reverse(
            'password_reset_confirm',
            kwargs={'uidb64': uidb64, 'token': token},
        )
        with patch.object(
            password_reset_token,
            '_now',
            return_value=(timezone.now() + timedelta(days=4)).replace(tzinfo=None),
        ):
            response = self.client.get(reset_path)

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Tautan reset tidak valid', status_code=400)

    def test_perubahan_email_membatalkan_token_reset(self):
        token = password_reset_token.make_token(self.user)
        self.member.email = 'changed@example.test'
        self.member.save(update_fields=('email',))

        self.assertFalse(password_reset_token.check_token(self.user, token))
