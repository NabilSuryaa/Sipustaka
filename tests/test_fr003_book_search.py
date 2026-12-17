from unittest.mock import Mock, patch

import pandas as pd
from django.db import connection
from django.test import Client, TransactionTestCase
from django.urls import reverse

from katalog.models import Anggota, Buku, Peminjaman, PermintaanPeminjaman, Reservasi, Users


class BookSearchTests(TransactionTestCase):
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
        PermintaanPeminjaman.objects.all().delete()
        Reservasi.objects.all().delete()
        Peminjaman.objects.all().delete()
        Anggota.objects.all().delete()
        Users.objects.all().delete()
        Buku.objects.all().delete()

        self.user = Users.objects.create_user(
            username='anggota-cari',
            password='SandiAman-123',
            role='anggota',
        )
        Anggota.objects.create(
            id_user=self.user,
            kode_anggota='NIM-CARI',
            nama='Anggota Cari',
            jenis_anggota='mahasiswa',
            email='cari@example.test',
            status_aktif=1,
        )
        self.client.force_login(
            self.user,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

    def make_book(self, judul, penulis, kategori='Fiksi', available=2, total=3):
        return Buku.objects.create(
            judul=judul,
            penulis=penulis,
            kategori=kategori,
            jumlah_tersedia=available,
            jumlah_total=total,
        )

    def test_pencarian_judul_dan_penulis_tidak_sensitif_huruf(self):
        self.make_book('Python untuk Semua', 'Ayu Penulis')
        self.make_book('Basis Data', 'Bima Pustaka')

        response = self.client.get(reverse('cari_buku'), {'q': 'pYtHoN'})
        self.assertContains(response, 'Python untuk Semua')
        self.assertNotContains(response, 'Basis Data')

        response = self.client.get(reverse('cari_buku'), {'q': 'bImA pUsTaKa'})
        self.assertContains(response, 'Basis Data')
        self.assertNotContains(response, 'Python untuk Semua')

    def test_filter_kategori(self):
        self.make_book('Novel Kampus', 'Ayu', kategori='Fiksi')
        self.make_book('Matematika Dasar', 'Bima', kategori='Sains')

        response = self.client.get(reverse('cari_buku'), {'kategori': 'Sains'})
        self.assertContains(response, 'Matematika Dasar')
        self.assertNotContains(response, 'Novel Kampus')

    def test_filter_status_tersedia_dan_dipinjam(self):
        self.make_book('Buku Tersedia', 'Ayu', available=2)
        self.make_book('Buku Dipinjam', 'Bima', available=0)

        response = self.client.get(reverse('cari_buku'), {'status': 'tersedia'})
        self.assertContains(response, 'Buku Tersedia')
        self.assertNotContains(response, 'Buku Dipinjam')

        response = self.client.get(reverse('cari_buku'), {'status': 'dipinjam'})
        self.assertContains(response, 'Buku Dipinjam')
        self.assertNotContains(response, 'Buku Tersedia')

    def test_hasil_kosong_menampilkan_pesan_dan_reset(self):
        response = self.client.get(reverse('cari_buku'), {'q': 'judul-yang-tidak-ada'})
        self.assertContains(response, 'Buku tidak ditemukan')
        self.assertContains(response, reverse('cari_buku'))

    def test_paginasi_delapan_buku_mempertahankan_filter(self):
        for index in range(10):
            self.make_book(f'Koleksi {index:02d}', 'Penulis', kategori='Fiksi')

        response = self.client.get(reverse('cari_buku'), {
            'q': 'koleksi',
            'kategori': 'Fiksi',
            'status': 'tersedia',
        })
        self.assertEqual(len(response.context['page_obj'].object_list), 8)
        self.assertContains(response, 'kategori=Fiksi')
        self.assertContains(response, 'status=tersedia')

    def test_available_book_can_be_requested_and_unavailable_book_can_be_reserved(self):
        dipinjam = self.make_book('Buku Sedang Dipinjam', 'Ayu', available=0)
        tersedia = self.make_book('Buku Tersedia', 'Bima', available=1)

        response = self.client.get(reverse('detail_buku', args=(dipinjam.pk,)))
        self.assertContains(response, reverse('reservasi_buku', args=(dipinjam.pk,)))
        self.assertContains(response, 'Reservasi buku ini')

        response = self.client.get(reverse('detail_buku', args=(tersedia.pk,)))
        self.assertContains(response, reverse('ajukan_peminjaman', args=(tersedia.pk,)))
        self.assertContains(response, 'Ajukan peminjaman')
        self.assertNotContains(response, reverse('reservasi_buku', args=(tersedia.pk,)))

    def test_member_can_request_available_book_once_and_cancel_pending_request(self):
        buku = self.make_book('Buku Permintaan', 'Penulis Uji', available=1, total=1)

        response = self.client.post(
            reverse('ajukan_peminjaman', args=(buku.pk,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        permintaan = PermintaanPeminjaman.objects.get(id_buku=buku)
        self.assertEqual(permintaan.status, 'menunggu')
        self.assertFalse(Peminjaman.objects.filter(id_buku=buku).exists())
        self.assertContains(response, 'Permintaan peminjaman berhasil dikirim')
        self.assertContains(response, 'Menunggu konfirmasi pustakawan')
        self.assertNotContains(response, 'Cetak bukti')

        response = self.client.get(reverse('detail_buku', args=(buku.pk,)))
        self.assertContains(response, 'menunggu konfirmasi pustakawan')
        self.assertNotContains(response, 'Ajukan peminjaman')

        self.client.post(reverse('ajukan_peminjaman', args=(buku.pk,)))
        self.assertEqual(
            PermintaanPeminjaman.objects.filter(id_anggota=permintaan.id_anggota, id_buku=buku).count(),
            1,
        )

        response = self.client.post(
            reverse('batalkan_permintaan_peminjaman', args=(permintaan.pk,)),
            follow=True,
        )
        permintaan.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(permintaan.status, 'dibatalkan')
        self.assertContains(response, 'berhasil dibatalkan')

    def test_member_can_print_confirmed_loan_receipt_only(self):
        buku = self.make_book('Buku Bukti', 'Penulis Uji')
        anggota = Anggota.objects.get(id_user=self.user)
        pinjaman = Peminjaman.objects.create(
            kode_transaksi='TRANSAKSI-ABC123',
            id_anggota=anggota,
            id_buku=buku,
            tanggal_pinjam='2026-12-17',
            tanggal_jatuh_tempo='2026-12-24',
            status_transaksi='dipinjam',
        )

        response = self.client.get(reverse('pinjaman_saya'))

        self.assertContains(
            response,
            reverse('bukti_peminjaman', args=(pinjaman.pk,)),
        )
        response = self.client.get(
            reverse('bukti_peminjaman', args=(pinjaman.pk,)),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, pinjaman.kode_transaksi)
        self.assertContains(response, 'Bukti Peminjaman Buku')
        self.assertContains(response, 'data:image/png;base64,')
        self.assertContains(response, f'alt="QR code untuk transaksi {pinjaman.kode_transaksi}"')
        self.assertContains(response, 'Jatuh tempo')
        self.assertContains(response, '2026')

        other_user = Users.objects.create_user(
            username='anggota-lain',
            password='SandiAman-123',
            role='anggota',
        )
        Anggota.objects.create(
            id_user=other_user,
            kode_anggota='NIM-LAIN',
            nama='Anggota Lain',
            status_aktif=1,
        )
        other_client = Client()
        other_client.force_login(
            other_user,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )
        response = other_client.get(
            reverse('bukti_peminjaman', args=(pinjaman.pk,)),
        )
        self.assertEqual(response.status_code, 404)

    def test_pending_request_has_no_receipt(self):
        buku = self.make_book('Buku Menunggu', 'Penulis Uji')
        permintaan = PermintaanPeminjaman.objects.create(
            id_anggota=Anggota.objects.get(id_user=self.user),
            id_buku=buku,
        )

        response = self.client.get(reverse('pinjaman_saya'))

        self.assertContains(response, 'Menunggu konfirmasi pustakawan')
        self.assertNotContains(response, 'Cetak bukti')
        self.assertEqual(
            self.client.get(reverse('bukti_peminjaman', args=(permintaan.pk,))).status_code,
            404,
        )

    def test_detail_buku_yang_tidak_ada_menampilkan_pesan_ramah(self):
        response = self.client.get(reverse('detail_buku', args=(999999,)))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'Detail buku tidak dapat dimuat', status_code=404)

    def test_buku_tanpa_sampul_mendapat_sampul_otomatis(self):
        buku = self.make_book('Buku Tanpa Sampul', 'Penulis Uji')

        for response in (
            self.client.get(reverse('cari_buku')),
            self.client.get(reverse('detail_buku', args=(buku.pk,))),
        ):
            self.assertContains(response, 'sip-cover-art')
            self.assertContains(response, 'sip-cover-title">Buku Tanpa Sampul</div>')

    def test_sampul_otomatis_tetap_tersedia_jika_gambar_sumber_gagal(self):
        buku = self.make_book('Gambar Rusak', 'Penulis Uji')
        buku.thumbnail = 'https://example.test/missing-cover.jpg'
        buku.save(update_fields=('thumbnail',))

        response = self.client.get(reverse('detail_buku', args=(buku.pk,)))

        self.assertContains(response, 'data-book-cover')
        self.assertContains(response, 'sip-cover-art')

    def test_member_pages_render_and_profile_can_be_updated(self):
        for route_name in ('pinjaman_saya', 'notifikasi_anggota', 'profil_anggota'):
            response = self.client.get(reverse(route_name))
            self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse('profil_anggota'), {
            'action': 'update_profile',
            'nama': 'Nama Diperbarui',
            'email': 'updated@example.test',
            'no_hp': '08123456789',
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Profil berhasil diperbarui.')
        self.assertTrue(Anggota.objects.filter(nama='Nama Diperbarui').exists())

        new_password = 'KataSandi-Baru-987!'
        response = self.client.post(reverse('profil_anggota'), {
            'action': 'change_password',
            'current_password': 'SandiAman-123',
            'new_password': new_password,
            'confirm_password': new_password,
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Kata sandi berhasil diubah.')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))

    def test_member_can_reserve_unavailable_book_once(self):
        buku = self.make_book('Buku Antrean', 'Penulis Uji', available=0, total=1)

        response = self.client.post(
            reverse('reservasi_buku', args=(buku.id_buku,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Reservasi.objects.filter(id_buku=buku).count(), 1)
        self.assertContains(response, 'Reservasi berhasil dibuat')

        self.client.post(reverse('reservasi_buku', args=(buku.id_buku,)))
        self.assertEqual(Reservasi.objects.filter(id_buku=buku).count(), 1)

    def test_available_book_cannot_be_reserved(self):
        buku = self.make_book('Buku Masih Ada', 'Penulis Uji', available=1, total=1)

        response = self.client.post(
            reverse('reservasi_buku', args=(buku.id_buku,)),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Reservasi.objects.filter(id_buku=buku).exists())
        self.assertContains(response, 'Reservasi hanya dapat dibuat untuk buku yang sedang tidak tersedia.')

    def test_recommendation_page_uses_member_recommendation_results(self):
        buku = self.make_book('Rekomendasi Uji', 'Penulis Uji')
        service = Mock()
        service.rekomendasi.return_value = pd.DataFrame({
            'id_buku': [buku.id_buku],
            'skor': [0.75],
        })
        service.buku = pd.DataFrame({
            'id_buku': [buku.id_buku],
            'judul': [buku.judul],
            'kategori': [buku.kategori],
        })
        service.pinjam = pd.DataFrame({
            'id_anggota': pd.Series(dtype='int64'),
            'id_buku': pd.Series(dtype='int64'),
        })

        with patch('ml.views.get_service', return_value=service):
            response = self.client.get(reverse('rekomendasi_buku'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rekomendasi Uji')
        self.assertContains(response, 'Pilihan populer')

    def test_recommendation_page_fills_from_catalog_when_model_book_id_is_missing(self):
        buku = self.make_book('Buku Katalog Admin', 'Penulis Uji')
        service = Mock()
        service.rekomendasi.return_value = pd.DataFrame({
            'id_buku': [99999],
            'skor': [0.75],
        })
        service.buku = pd.DataFrame({
            'id_buku': [99999],
            'judul': ['Buku Model Lama'],
            'kategori': ['Fiksi'],
        })
        service.pinjam = pd.DataFrame({
            'id_anggota': pd.Series(dtype='int64'),
            'id_buku': pd.Series(dtype='int64'),
        })

        with patch('ml.views.get_service', return_value=service):
            response = self.client.get(reverse('rekomendasi_buku'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, buku.judul)
        self.assertContains(response, 'Pilihan populer')

    def test_tanpa_login_diarahkan_ke_login(self):
        response = Client().get(reverse('cari_buku'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_peran_selain_anggota_mendapat_403(self):
        librarian = Users.objects.create_user(
            username='pustakawan-cari',
            password='SandiAman-123',
            role='pustakawan',
        )
        self.client.force_login(
            librarian,
            backend='katalog.auth_backends.MemberAuthenticationBackend',
        )

        response = self.client.get(reverse('cari_buku'))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'Akses tidak tersedia', status_code=403)
