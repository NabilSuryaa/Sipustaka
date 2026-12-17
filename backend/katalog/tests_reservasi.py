"""Pengujian FR007 Reservasi pada alur yang sudah ada di views.py (unit dan black-box).

Dijalankan dengan Django (bukan pytest):
    python manage.py test katalog.tests_reservasi --settings=sipustaka_project.test_settings

Kondisi awal tiap skenario: satu buku (jumlah_total 1, jumlah_tersedia 0),
tiga anggota (agt1, agt2, agt3) dan satu pustakawan.
"""
from datetime import timedelta

from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from katalog.models import (
    Anggota,
    Buku,
    KonfigurasiSistem,
    Peminjaman,
    Reservasi,
    Users,
)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DasarReservasi(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tabel_dibuat = []
        ada = set(connection.introspection.table_names())
        with connection.schema_editor() as editor:
            for model in (Buku, Users, Anggota, Peminjaman):
                if model._meta.db_table not in ada:
                    editor.create_model(model)
                    cls.tabel_dibuat.append(model)
                    ada.add(model._meta.db_table)

    @classmethod
    def tearDownClass(cls):
        if cls.tabel_dibuat:
            with connection.schema_editor() as editor:
                for model in reversed(cls.tabel_dibuat):
                    editor.delete_model(model)
        super().tearDownClass()

    def setUp(self):
        Reservasi.objects.all().delete()
        Peminjaman.objects.all().delete()
        Anggota.objects.all().delete()
        Users.objects.all().delete()
        Buku.objects.all().delete()
        KonfigurasiSistem.objects.get_or_create(pk=1)

        self.buku = Buku.objects.create(
            judul='Buku Uji Reservasi', penulis='Penulis Uji',
            jumlah_total=1, jumlah_tersedia=0,
        )
        self.u1, self.a1 = self.buat_anggota(1)
        self.u2, self.a2 = self.buat_anggota(2)
        self.u3, self.a3 = self.buat_anggota(3)
        self.pustakawan = Users.objects.create_user(
            username='pustakawan1', password='x', role='pustakawan',
        )

    def buat_anggota(self, n):
        user = Users.objects.create_user(username=f'agt{n}', password='x', role='anggota')
        anggota = Anggota.objects.create(
            id_user=user, kode_anggota=f'AGT-{n:04d}',
            nama=f'Anggota Uji {n}', status_aktif=1,
        )
        return user, anggota

    def stok(self):
        return Buku.objects.get(pk=self.buku.pk).jumlah_tersedia

    def set_stok(self, nilai, total=None):
        data = {'jumlah_tersedia': nilai}
        if total is not None:
            data['jumlah_total'] = total
        Buku.objects.filter(pk=self.buku.pk).update(**data)

    def reservasi(self, anggota, status='menunggu', **kw):
        return Reservasi.objects.create(
            id_anggota=anggota, id_buku=self.buku, status=status, **kw
        )

    def pinjaman_aktif(self, anggota, kode):
        hari_ini = timezone.localdate()
        return Peminjaman.objects.create(
            kode_transaksi=kode, id_anggota=anggota, id_buku=self.buku,
            tanggal_pinjam=hari_ini - timedelta(days=3),
            tanggal_jatuh_tempo=hari_ini + timedelta(days=4),
            status_transaksi='dipinjam',
        )

    def refresh(self, *objek):
        for o in objek:
            o.refresh_from_db()

    def url_reservasi(self):
        return reverse('reservasi_buku', args=[self.buku.pk])


class TestMembuatReservasi(DasarReservasi):
    def test_r01_berhasil_saat_stok_nol(self):
        """R01: anggota mereservasi buku stok 0 -> 302 ke Pinjaman Saya, reservasi menunggu."""
        self.client.force_login(self.u1)
        resp = self.client.post(self.url_reservasi())
        self.assertRedirects(resp, reverse('pinjaman_saya'), fetch_redirect_response=False)
        r = Reservasi.objects.get()
        self.assertEqual(r.status, 'menunggu')
        self.assertEqual(r.id_anggota_id, self.a1.id_anggota)

    def test_r02_ditolak_saat_stok_masih_ada(self):
        """R02: stok > 0 -> tidak ada reservasi, kembali ke Detail Buku."""
        self.set_stok(1)
        self.client.force_login(self.u1)
        resp = self.client.post(self.url_reservasi())
        self.assertRedirects(
            resp, reverse('detail_buku', args=[self.buku.pk]), fetch_redirect_response=False
        )
        self.assertEqual(Reservasi.objects.count(), 0)

    def test_r03_reservasi_ganda_tidak_dibuat(self):
        """R03: reservasi dua kali oleh anggota yang sama -> hanya 1 tersimpan."""
        self.client.force_login(self.u1)
        self.client.post(self.url_reservasi())
        self.client.post(self.url_reservasi())
        self.assertEqual(Reservasi.objects.count(), 1)

    def test_r04_pustakawan_ditolak(self):
        """R04: pustakawan mencoba mereservasi -> 403, tidak ada reservasi."""
        self.client.force_login(self.pustakawan)
        resp = self.client.post(self.url_reservasi())
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(Reservasi.objects.count(), 0)

    def test_r05_get_ditolak(self):
        """R05: akses tombol reservasi lewat GET -> 405."""
        self.client.force_login(self.u1)
        self.assertEqual(self.client.get(self.url_reservasi()).status_code, 405)

    def test_r06_belum_login_diarahkan_ke_login(self):
        """R06: tanpa login -> 302 ke halaman login, tidak ada reservasi."""
        resp = self.client.post(self.url_reservasi())
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse('login'), resp['Location'])
        self.assertEqual(Reservasi.objects.count(), 0)

    def test_r07_buku_tidak_ada_404(self):
        """R07: reservasi untuk id buku yang tidak ada -> 404."""
        self.client.force_login(self.u1)
        resp = self.client.post(reverse('reservasi_buku', args=[999999]))
        self.assertEqual(resp.status_code, 404)

    def test_r08_detail_buku_menampilkan_antrean(self):
        """R08: detail buku untuk anggota yang antre ke-2 menampilkan 'antrean ke-2'."""
        self.reservasi(self.a1)
        self.reservasi(self.a2)
        self.client.force_login(self.u2)
        resp = self.client.get(reverse('detail_buku', args=[self.buku.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'antrean ke-2')


class TestPengembalian(DasarReservasi):
    def test_r09_pengembalian_menyiapkan_antrean_pertama(self):
        """R09: buku dikembalikan, ada 2 antrean -> antrean pertama siap_diambil dengan
        pickup_deadline = hari ini + batas konfigurasi, antrean kedua tetap menunggu,
        stok tetap 0."""
        p = self.pinjaman_aktif(self.a3, 'TRX-UJI-1')
        r1 = self.reservasi(self.a1)
        r2 = self.reservasi(self.a2)
        self.client.force_login(self.pustakawan)
        self.client.post(reverse('proses_pengembalian', args=[p.pk]))
        self.refresh(r1, r2)
        batas = KonfigurasiSistem.objects.get(pk=1).batas_reservasi_diambil_hari
        self.assertEqual(r1.status, 'siap_diambil')
        self.assertEqual(r1.pickup_deadline, timezone.localdate() + timedelta(days=batas))
        self.assertEqual(r2.status, 'menunggu')
        self.assertEqual(self.stok(), 0)

    def test_r10_pengembalian_tanpa_antrean_menambah_stok(self):
        """R10: buku dikembalikan tanpa antrean -> stok bertambah 1."""
        p = self.pinjaman_aktif(self.a3, 'TRX-UJI-2')
        self.client.force_login(self.pustakawan)
        self.client.post(reverse('proses_pengembalian', args=[p.pk]))
        self.assertEqual(self.stok(), 1)


class TestPembatalanDanKedaluwarsa(DasarReservasi):
    def test_r11_anggota_membatalkan_reservasi_sendiri(self):
        """R11: anggota membatalkan reservasi menunggu -> status dibatalkan, stok tetap 0."""
        r1 = self.reservasi(self.a1)
        self.client.force_login(self.u1)
        resp = self.client.post(reverse('batalkan_reservasi', args=[r1.pk]))
        self.assertRedirects(resp, reverse('pinjaman_saya'), fetch_redirect_response=False)
        self.refresh(r1)
        self.assertEqual(r1.status, 'dibatalkan')
        self.assertEqual(self.stok(), 0)

    def test_r12_anggota_tidak_boleh_membatalkan_reservasi_orang_lain(self):
        """R12: anggota lain mencoba membatalkan reservasi -> status tidak berubah."""
        r1 = self.reservasi(self.a1)
        self.client.force_login(self.u2)
        self.client.post(reverse('batalkan_reservasi', args=[r1.pk]))
        self.refresh(r1)
        self.assertEqual(r1.status, 'menunggu')

    def test_r13_batal_siap_diambil_dioper_ke_antrean_berikutnya(self):
        """R13: reservasi siap_diambil dibatalkan, ada antrean -> berikutnya siap_diambil,
        stok tetap 0."""
        r1 = self.reservasi(self.a1, 'siap_diambil', pickup_deadline=timezone.localdate())
        r2 = self.reservasi(self.a2)
        self.client.force_login(self.u1)
        self.client.post(reverse('batalkan_reservasi', args=[r1.pk]))
        self.refresh(r1, r2)
        self.assertEqual(r1.status, 'dibatalkan')
        self.assertEqual(r2.status, 'siap_diambil')
        self.assertEqual(self.stok(), 0)

    def test_r14_batal_siap_diambil_tanpa_antrean_stok_kembali(self):
        """R14: reservasi siap_diambil dibatalkan, tanpa antrean -> stok jadi 1."""
        r1 = self.reservasi(self.a1, 'siap_diambil', pickup_deadline=timezone.localdate())
        self.client.force_login(self.u1)
        self.client.post(reverse('batalkan_reservasi', args=[r1.pk]))
        self.assertEqual(self.stok(), 1)

    def test_r15_batal_dua_kali_ditolak(self):
        """R15: reservasi yang sudah dibatalkan tidak bisa dibatalkan lagi (status tetap)."""
        r1 = self.reservasi(self.a1, 'dibatalkan')
        self.client.force_login(self.u1)
        self.client.post(reverse('batalkan_reservasi', args=[r1.pk]))
        self.refresh(r1)
        self.assertEqual(r1.status, 'dibatalkan')
        self.assertEqual(self.stok(), 0)

    def test_r16_pustakawan_menandai_kedaluwarsa(self):
        """R16: pustakawan 'Lewati antrean' pada reservasi lewat batas ambil -> kedaluwarsa,
        antrean berikutnya siap_diambil."""
        kemarin = timezone.localdate() - timedelta(days=1)
        r1 = self.reservasi(self.a1, 'siap_diambil', pickup_deadline=kemarin)
        r2 = self.reservasi(self.a2)
        self.client.force_login(self.pustakawan)
        self.client.post(reverse('batalkan_reservasi', args=[r1.pk]), {'aksi': 'kedaluwarsa'})
        self.refresh(r1, r2)
        self.assertEqual(r1.status, 'kedaluwarsa')
        self.assertEqual(r2.status, 'siap_diambil')

    def test_r17_aksi_kedaluwarsa_sebelum_batas_menjadi_dibatalkan(self):
        """R17: aksi kedaluwarsa pada reservasi yang belum lewat batas -> dicatat dibatalkan,
        bukan kedaluwarsa."""
        besok = timezone.localdate() + timedelta(days=1)
        r1 = self.reservasi(self.a1, 'siap_diambil', pickup_deadline=besok)
        self.client.force_login(self.pustakawan)
        self.client.post(reverse('batalkan_reservasi', args=[r1.pk]), {'aksi': 'kedaluwarsa'})
        self.refresh(r1)
        self.assertEqual(r1.status, 'dibatalkan')


class TestPeminjamanReservasi(DasarReservasi):
    def pinjam(self, anggota):
        self.client.force_login(self.pustakawan)
        return self.client.post(reverse('proses_peminjaman'), {
            'id_anggota': anggota.id_anggota,
            'id_buku': self.buku.pk,
        })

    def test_r18_pemilik_reservasi_meminjam(self):
        """R18: pemilik reservasi siap_diambil dipinjamkan -> Peminjaman dibuat, reservasi
        selesai, stok tidak berkurang lagi (tetap 0)."""
        r1 = self.reservasi(self.a1, 'siap_diambil', pickup_deadline=timezone.localdate())
        self.pinjam(self.a1)
        self.refresh(r1)
        self.assertEqual(r1.status, 'selesai')
        self.assertEqual(Peminjaman.objects.filter(id_anggota=self.a1).count(), 1)
        self.assertEqual(self.stok(), 0)

    def test_r19_anggota_lain_ditolak_saat_buku_ditahan(self):
        """R19: buku ditahan untuk a1 (stok 0), a2 dipinjamkan -> ditolak, tidak ada Peminjaman."""
        self.reservasi(self.a1, 'siap_diambil', pickup_deadline=timezone.localdate())
        self.pinjam(self.a2)
        self.assertEqual(Peminjaman.objects.count(), 0)

    def test_r23_peminjaman_biasa_mengurangi_stok(self):
        """R23: peminjaman tanpa reservasi membuat transaksi dan mengurangi stok tersedia."""
        self.set_stok(1)

        self.pinjam(self.a1)

        self.assertEqual(Peminjaman.objects.filter(id_anggota=self.a1).count(), 1)
        self.assertEqual(self.stok(), 0)


class TestKelolaReservasi(DasarReservasi):
    def test_r20_pustakawan_membuka_kelola_reservasi(self):
        """R20: pustakawan membuka halaman Kelola Reservasi -> 200, memuat nama pemesan."""
        self.reservasi(self.a1)
        self.client.force_login(self.pustakawan)
        resp = self.client.get(reverse('kelola_reservasi'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Anggota Uji 1')

    def test_r21_anggota_tidak_boleh_membuka_kelola_reservasi(self):
        """R21: anggota membuka Kelola Reservasi -> 403."""
        self.client.force_login(self.u1)
        self.assertEqual(self.client.get(reverse('kelola_reservasi')).status_code, 403)

    def test_r22_filter_status(self):
        """R22: filter status=selesai hanya menampilkan reservasi selesai."""
        self.reservasi(self.a1, 'selesai')
        self.reservasi(self.a2)
        self.client.force_login(self.pustakawan)
        resp = self.client.get(reverse('kelola_reservasi'), {'status': 'selesai'})
        self.assertContains(resp, 'Anggota Uji 1')
        self.assertNotContains(resp, 'Anggota Uji 2')


class TestTemuanCelah(DasarReservasi):
    """Perilaku yang SEHARUSNYA terjadi. Bila gagal, itu temuan untuk tim."""

    def test_c01_anggota_yang_sedang_meminjam_tidak_boleh_mereservasi(self):
        """C01: anggota yang sedang meminjam buku itu tidak boleh mereservasinya."""
        self.pinjaman_aktif(self.a1, 'TRX-UJI-3')
        self.client.force_login(self.u1)
        self.client.post(self.url_reservasi())
        self.assertEqual(Reservasi.objects.count(), 0)

    def test_c02_eksemplar_bebas_tetap_bisa_dipinjam_anggota_lain(self):
        """C02: buku 2 eksemplar, satu ditahan untuk a1 dan satu bebas (stok 1).
        Anggota a2 seharusnya bisa meminjam eksemplar yang bebas."""
        self.set_stok(1, total=2)
        reservasi = self.reservasi(
            self.a1, 'siap_diambil', pickup_deadline=timezone.localdate()
        )
        self.client.force_login(self.pustakawan)
        self.client.post(reverse('proses_peminjaman'), {
            'id_anggota': self.a2.id_anggota, 'id_buku': self.buku.pk,
        })
        self.refresh(reservasi)
        self.assertEqual(Peminjaman.objects.filter(id_anggota=self.a2).count(), 1)
        self.assertEqual(reservasi.status, 'siap_diambil')
        self.assertEqual(self.stok(), 0)