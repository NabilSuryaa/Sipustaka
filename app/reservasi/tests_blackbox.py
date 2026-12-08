"""Black-Box Testing FR007 Reservasi: halaman Kelola Reservasi dan endpoint aksinya.

Data: hasil seed_sipustaka (katalog asli). Buku 'Enormous Room' (id 1),
anggota AGT-0001, AGT-0002, AGT-0003.
Kondisi awal tiap skenario:
  AGT-0001 = Siap diambil, AGT-0002 = Menunggu (antrean 1), AGT-0003 = Menunggu (antrean 2)
"""
import io
from datetime import timedelta

from django.core.management import call_command
from django.db.models import F
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from katalog.models import Anggota, Buku

from .models import Reservasi
from .services import buat_reservasi, proses_pengembalian

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BlackBoxKelolaReservasi(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_sipustaka', stdout=io.StringIO())

    def setUp(self):
        Buku.objects.filter(pk=1).update(jumlah_tersedia=0)
        self.buku = Buku.objects.get(pk=1)
        a1 = Anggota.objects.get(kode_anggota='AGT-0001')
        a2 = Anggota.objects.get(kode_anggota='AGT-0002')
        a3 = Anggota.objects.get(kode_anggota='AGT-0003')
        self.r1 = buat_reservasi(a1, self.buku)
        self.r2 = buat_reservasi(a2, self.buku)
        self.r3 = buat_reservasi(a3, self.buku)
        # satu eksemplar dikembalikan -> ditahan untuk antrean pertama
        Buku.objects.filter(pk=1).update(jumlah_tersedia=F('jumlah_tersedia') + 1)
        proses_pengembalian(self.buku)
        for r in (self.r1, self.r2, self.r3):
            r.refresh_from_db()

    def stok(self):
        return Buku.objects.get(pk=1).jumlah_tersedia

    def test_b01_halaman_tampil_dengan_data_asli(self):
        """BB-R01: GET /kelola-reservasi/ -> 200, memuat judul buku, kode anggota,
        dan ketiga status."""
        resp = self.client.get(reverse('kelola_reservasi'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Enormous Room')
        for kode in ('AGT-0001', 'AGT-0002', 'AGT-0003'):
            self.assertContains(resp, kode)
        self.assertContains(resp, 'Siap diambil')
        self.assertContains(resp, 'Menunggu')

    def test_b02_tombol_aksi_sesuai_status(self):
        """BB-R02: tombol Selesaikan hanya untuk Siap diambil (1 baris);
        tombol Batalkan untuk semua reservasi aktif (3 baris)."""
        resp = self.client.get(reverse('kelola_reservasi'))
        self.assertContains(resp, '>Selesaikan</button>', count=1)
        self.assertContains(resp, '>Batalkan</button>', count=3)

    def test_b03_filter_status_menunggu(self):
        """BB-R03: ?status=Menunggu -> hanya AGT-0002 dan AGT-0003 tampil."""
        resp = self.client.get(reverse('kelola_reservasi'), {'status': 'Menunggu'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'AGT-0002')
        self.assertContains(resp, 'AGT-0003')
        self.assertNotContains(resp, 'AGT-0001')

    def test_b04_pencarian_judul_dan_tidak_ditemukan(self):
        """BB-R04: q=Enormous -> 3 reservasi tampil; q=zzzzxx -> pesan kosong."""
        resp = self.client.get(reverse('kelola_reservasi'), {'q': 'Enormous'})
        self.assertContains(resp, 'AGT-0001')
        resp = self.client.get(reverse('kelola_reservasi'), {'q': 'zzzzxx'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Belum ada reservasi yang cocok.')

    def test_b05_status_filter_tidak_valid_diabaikan(self):
        """BB-R05: ?status=Ngawur -> tidak error, semua reservasi tampil."""
        resp = self.client.get(reverse('kelola_reservasi'), {'status': 'Ngawur'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'AGT-0001')
        self.assertContains(resp, 'AGT-0003')

    def test_b06_halaman_kosong_bila_tidak_ada_reservasi(self):
        """BB-R06: tanpa reservasi -> 200 dan pesan 'Belum ada reservasi yang cocok.'"""
        Reservasi.objects.all().delete()
        resp = self.client.get(reverse('kelola_reservasi'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Belum ada reservasi yang cocok.')

    def test_b07_batalkan_siap_diambil_meneruskan_ke_antrean_berikutnya(self):
        """BB-R07: POST batal pada AGT-0001 -> 302, AGT-0001 Dibatalkan,
        AGT-0002 Siap diambil, AGT-0003 naik ke antrean 1, stok tetap 0."""
        resp = self.client.post(reverse('aksi_batalkan', args=[self.r1.pk]), follow=True)
        self.assertEqual(resp.redirect_chain[0][1], 302)
        self.assertContains(resp, 'dibatalkan.')
        for r in (self.r1, self.r2, self.r3):
            r.refresh_from_db()
        self.assertEqual(self.r1.status, Reservasi.DIBATALKAN)
        self.assertEqual(self.r2.status, Reservasi.SIAP_DIAMBIL)
        self.assertEqual(self.r3.antrean, 1)
        self.assertEqual(self.stok(), 0)

    def test_b08_selesaikan_siap_diambil(self):
        """BB-R08: POST selesai pada AGT-0001 -> 302, status Selesai, stok tidak berubah."""
        stok_awal = self.stok()
        resp = self.client.post(reverse('aksi_selesaikan', args=[self.r1.pk]), follow=True)
        self.assertEqual(resp.redirect_chain[0][1], 302)
        self.assertContains(resp, 'ditandai Selesai.')
        self.r1.refresh_from_db()
        self.assertEqual(self.r1.status, Reservasi.SELESAI)
        self.assertEqual(self.stok(), stok_awal)

    def test_b09_selesaikan_reservasi_menunggu_ditolak(self):
        """BB-R09: POST selesai pada AGT-0002 (Menunggu) -> pesan kesalahan,
        status tetap Menunggu."""
        resp = self.client.post(reverse('aksi_selesaikan', args=[self.r2.pk]), follow=True)
        self.assertContains(resp, 'Hanya reservasi berstatus Siap diambil')
        self.r2.refresh_from_db()
        self.assertEqual(self.r2.status, Reservasi.MENUNGGU)

    def test_b10_batalkan_dua_kali_ditolak(self):
        """BB-R10: batal pada reservasi yang sudah Dibatalkan -> pesan 'sudah tidak aktif'."""
        self.client.post(reverse('aksi_batalkan', args=[self.r2.pk]))
        resp = self.client.post(reverse('aksi_batalkan', args=[self.r2.pk]), follow=True)
        self.assertContains(resp, 'sudah tidak aktif')

    def test_b11_proses_kedaluwarsa(self):
        """BB-R11: batas ambil AGT-0001 dilewatkan, POST kedaluwarsa -> AGT-0001 Kedaluwarsa,
        AGT-0002 Siap diambil."""
        Reservasi.objects.filter(pk=self.r1.pk).update(
            batas_ambil=timezone.now() - timedelta(hours=1)
        )
        resp = self.client.post(reverse('aksi_kedaluwarsa'), follow=True)
        self.assertContains(resp, '1 reservasi diubah menjadi Kedaluwarsa.')
        self.r1.refresh_from_db()
        self.r2.refresh_from_db()
        self.assertEqual(self.r1.status, Reservasi.KEDALUWARSA)
        self.assertEqual(self.r2.status, Reservasi.SIAP_DIAMBIL)

    def test_b12_aksi_lewat_get_ditolak(self):
        """BB-R12: akses aksi lewat GET (tautan biasa) -> 405, data tidak berubah."""
        for nama, args in (('aksi_batalkan', [self.r1.pk]),
                           ('aksi_selesaikan', [self.r1.pk]),
                           ('aksi_kedaluwarsa', [])):
            resp = self.client.get(reverse(nama, args=args))
            self.assertEqual(resp.status_code, 405)
        self.r1.refresh_from_db()
        self.assertEqual(self.r1.status, Reservasi.SIAP_DIAMBIL)

    def test_b13_id_tidak_ada_menghasilkan_404(self):
        """BB-R13: POST batal untuk id yang tidak ada -> 404."""
        resp = self.client.post(reverse('aksi_batalkan', args=[999999]))
        self.assertEqual(resp.status_code, 404)