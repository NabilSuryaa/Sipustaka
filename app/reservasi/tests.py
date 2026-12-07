"""Unit Testing FR007 Reservasi: aturan bisnis di reservasi/services.py.

Setiap tes memakai database uji sementara (dibuat dan dihapus otomatis oleh Django).
"""
from datetime import date, timedelta

from django.test import TestCase
from django.utils import timezone

from katalog.models import Anggota, Buku, Peminjaman

from .models import BATAS_AMBIL_HARI, Reservasi
from .services import (
    ReservasiError,
    batalkan_reservasi,
    buat_reservasi,
    cek_ada_antrean,
    kedaluwarsakan_reservasi,
    proses_pengembalian,
    selesaikan_reservasi,
)


class DasarReservasi(TestCase):
    def setUp(self):
        self.buku = Buku.objects.create(
            judul="Buku Uji", jumlah_total=1, jumlah_tersedia=0
        )
        self.a1 = Anggota.objects.create(kode_anggota="A001", nama="Anggota Satu")
        self.a2 = Anggota.objects.create(kode_anggota="A002", nama="Anggota Dua")
        self.a3 = Anggota.objects.create(kode_anggota="A003", nama="Anggota Tiga")

    def stok(self):
        self.buku.refresh_from_db()
        return self.buku.jumlah_tersedia

    def simulasi_buku_kembali(self):
        """Meniru kode pengembalian (Amalia): stok bertambah 1, lalu hook dipanggil."""
        Buku.objects.filter(pk=self.buku.pk).update(
            jumlah_tersedia=self.stok() + 1
        )
        return proses_pengembalian(self.buku)


class TestBuatReservasi(DasarReservasi):
    def test_r01_berhasil_saat_stok_nol(self):
        """UT-R01: stok 0 -> reservasi dibuat, status Menunggu, antrean 1."""
        r = buat_reservasi(self.a1, self.buku)
        self.assertEqual(r.status, Reservasi.MENUNGGU)
        self.assertEqual(r.antrean, 1)

    def test_r02_ditolak_saat_stok_masih_ada(self):
        """UT-R02: stok > 0 -> ReservasiError, tidak ada reservasi tersimpan."""
        Buku.objects.filter(pk=self.buku.pk).update(jumlah_tersedia=2)
        with self.assertRaises(ReservasiError):
            buat_reservasi(self.a1, self.buku)
        self.assertEqual(Reservasi.objects.count(), 0)

    def test_r03_ditolak_reservasi_ganda(self):
        """UT-R03: anggota yang sama mengantre dua kali untuk buku yang sama ditolak."""
        buat_reservasi(self.a1, self.buku)
        with self.assertRaises(ReservasiError):
            buat_reservasi(self.a1, self.buku)
        self.assertEqual(Reservasi.objects.count(), 1)

    def test_r04_ditolak_anggota_tidak_aktif(self):
        """UT-R04: anggota dengan status_aktif 0 ditolak."""
        self.a1.status_aktif = 0
        self.a1.save()
        with self.assertRaises(ReservasiError):
            buat_reservasi(self.a1, self.buku)

    def test_r05_ditolak_bila_sedang_meminjam_buku_itu(self):
        """UT-R05: anggota yang sedang meminjam buku tersebut (status 'dipinjam',
        tanggal_kembali terisi seperti pada fungsi peminjaman) tidak boleh mereservasi."""
        Peminjaman.objects.create(
            kode_transaksi="TRX-UJI-1",
            id_anggota=self.a1,
            id_buku=self.buku,
            tanggal_pinjam=date.today(),
            tanggal_jatuh_tempo=date.today() + timedelta(days=7),
            tanggal_kembali=date.today() + timedelta(days=7),
            status_transaksi='dipinjam',
        )
        with self.assertRaises(ReservasiError):
            buat_reservasi(self.a1, self.buku)

    def test_r06_nomor_antrean_berurutan(self):
        """UT-R06: tiga anggota mengantre -> nomor antrean 1, 2, 3."""
        r1 = buat_reservasi(self.a1, self.buku)
        r2 = buat_reservasi(self.a2, self.buku)
        r3 = buat_reservasi(self.a3, self.buku)
        self.assertEqual([r1.antrean, r2.antrean, r3.antrean], [1, 2, 3])


class TestPengembalian(DasarReservasi):
    def test_r07_pengembalian_menyiapkan_antrean_pertama(self):
        """UT-R07: buku kembali -> antrean pertama Siap diambil, stok ditahan (0),
        antrean kedua naik jadi nomor 1."""
        r1 = buat_reservasi(self.a1, self.buku)
        r2 = buat_reservasi(self.a2, self.buku)
        hasil = self.simulasi_buku_kembali()
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual(hasil.pk, r1.pk)
        self.assertEqual(r1.status, Reservasi.SIAP_DIAMBIL)
        self.assertEqual(r1.antrean, 0)
        self.assertEqual(r2.status, Reservasi.MENUNGGU)
        self.assertEqual(r2.antrean, 1)
        self.assertEqual(self.stok(), 0)

    def test_r08_batas_ambil_sesuai_konstanta(self):
        """UT-R08: batas_ambil = sekarang + BATAS_AMBIL_HARI (toleransi 1 menit)."""
        r1 = buat_reservasi(self.a1, self.buku)
        self.simulasi_buku_kembali()
        r1.refresh_from_db()
        harapan = timezone.now() + timedelta(days=BATAS_AMBIL_HARI)
        selisih = abs((r1.batas_ambil - harapan).total_seconds())
        self.assertLess(selisih, 60)

    def test_r09_pengembalian_tanpa_antrean(self):
        """UT-R09: tidak ada antrean -> hook mengembalikan None, stok tetap bertambah 1."""
        hasil = self.simulasi_buku_kembali()
        self.assertIsNone(hasil)
        self.assertEqual(self.stok(), 1)


class TestPembatalanDanKedaluwarsa(DasarReservasi):
    def test_r10_batal_saat_menunggu_menyusun_ulang_antrean(self):
        """UT-R10: antrean 1 batal -> yang tadinya nomor 2 menjadi nomor 1."""
        r1 = buat_reservasi(self.a1, self.buku)
        r2 = buat_reservasi(self.a2, self.buku)
        batalkan_reservasi(r1)
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual(r1.status, Reservasi.DIBATALKAN)
        self.assertEqual(r2.antrean, 1)

    def test_r11_batal_saat_siap_diambil_diberikan_ke_berikutnya(self):
        """UT-R11: reservasi Siap diambil dibatalkan, ada antrean -> berikutnya Siap diambil,
        stok tetap 0."""
        r1 = buat_reservasi(self.a1, self.buku)
        r2 = buat_reservasi(self.a2, self.buku)
        self.simulasi_buku_kembali()
        batalkan_reservasi(r1)
        r2.refresh_from_db()
        self.assertEqual(r2.status, Reservasi.SIAP_DIAMBIL)
        self.assertEqual(self.stok(), 0)

    def test_r12_batal_saat_siap_diambil_tanpa_antrean_stok_kembali(self):
        """UT-R12: reservasi Siap diambil dibatalkan, tidak ada antrean -> stok jadi 1."""
        r1 = buat_reservasi(self.a1, self.buku)
        self.simulasi_buku_kembali()
        batalkan_reservasi(r1)
        self.assertEqual(self.stok(), 1)

    def test_r13_batal_dua_kali_ditolak(self):
        """UT-R13: reservasi yang sudah Dibatalkan tidak bisa dibatalkan lagi."""
        r1 = buat_reservasi(self.a1, self.buku)
        batalkan_reservasi(r1)
        with self.assertRaises(ReservasiError):
            batalkan_reservasi(r1)

    def test_r14_kedaluwarsa_melepas_ke_antrean_berikutnya(self):
        """UT-R14: lewat batas_ambil -> Kedaluwarsa, antrean berikutnya Siap diambil."""
        r1 = buat_reservasi(self.a1, self.buku)
        r2 = buat_reservasi(self.a2, self.buku)
        self.simulasi_buku_kembali()
        Reservasi.objects.filter(pk=r1.pk).update(
            batas_ambil=timezone.now() - timedelta(hours=1)
        )
        jumlah = kedaluwarsakan_reservasi()
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual(jumlah, 1)
        self.assertEqual(r1.status, Reservasi.KEDALUWARSA)
        self.assertEqual(r2.status, Reservasi.SIAP_DIAMBIL)

    def test_r15_belum_lewat_batas_tidak_diubah(self):
        """UT-R15: batas_ambil belum lewat -> tidak ada yang kedaluwarsa."""
        r1 = buat_reservasi(self.a1, self.buku)
        self.simulasi_buku_kembali()
        jumlah = kedaluwarsakan_reservasi()
        r1.refresh_from_db()
        self.assertEqual(jumlah, 0)
        self.assertEqual(r1.status, Reservasi.SIAP_DIAMBIL)


class TestSelesaiDanAntrean(DasarReservasi):
    def test_r16_selesaikan_reservasi_siap_diambil(self):
        """UT-R16: Siap diambil -> Selesai, stok tidak berubah."""
        r1 = buat_reservasi(self.a1, self.buku)
        self.simulasi_buku_kembali()
        stok_sebelum = self.stok()
        selesaikan_reservasi(r1)
        r1.refresh_from_db()
        self.assertEqual(r1.status, Reservasi.SELESAI)
        self.assertEqual(self.stok(), stok_sebelum)

    def test_r17_selesaikan_status_salah_ditolak(self):
        """UT-R17: reservasi berstatus Menunggu tidak bisa diselesaikan."""
        r1 = buat_reservasi(self.a1, self.buku)
        with self.assertRaises(ReservasiError):
            selesaikan_reservasi(r1)

    def test_r18_cek_ada_antrean(self):
        """UT-R18: cek_ada_antrean False tanpa antrean, True bila ada yang Menunggu,
        False lagi setelah antrean dibatalkan."""
        self.assertFalse(cek_ada_antrean(self.buku.pk))
        r1 = buat_reservasi(self.a1, self.buku)
        self.assertTrue(cek_ada_antrean(self.buku.pk))
        batalkan_reservasi(r1)
        self.assertFalse(cek_ada_antrean(self.buku.pk))

    def test_r19_reservasi_baru_boleh_setelah_yang_lama_dibatalkan(self):
        """UT-R19: reservasi lama yang Dibatalkan tidak menghalangi reservasi baru."""
        r1 = buat_reservasi(self.a1, self.buku)
        batalkan_reservasi(r1)
        r_baru = buat_reservasi(self.a1, self.buku)
        self.assertEqual(r_baru.status, Reservasi.MENUNGGU)

    def test_r20_pinjaman_lama_yang_sudah_dikembalikan_tidak_menghalangi(self):
        """UT-R20: pinjaman berstatus 'dikembalikan' tidak menghalangi reservasi."""
        Peminjaman.objects.create(
            kode_transaksi="TRX-UJI-2",
            id_anggota=self.a1,
            id_buku=self.buku,
            tanggal_pinjam=date.today() - timedelta(days=10),
            tanggal_jatuh_tempo=date.today() - timedelta(days=3),
            tanggal_kembali=date.today() - timedelta(days=5),
            status_transaksi='dikembalikan',
        )
        r = buat_reservasi(self.a1, self.buku)
        self.assertEqual(r.status, Reservasi.MENUNGGU)