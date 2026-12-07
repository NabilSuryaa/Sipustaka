from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from katalog.models import Buku, Peminjaman

from .models import BATAS_AMBIL_HARI, Reservasi


class ReservasiError(Exception):
    """Dilempar bila aturan reservasi dilanggar. Pesannya aman ditampilkan ke pengguna."""


# ---------- Fungsi bantu (internal) ----------

def _antrean_menunggu(buku):
    return Reservasi.objects.filter(
        buku=buku, status=Reservasi.MENUNGGU
    ).order_by('tanggal_reservasi', 'id_reservasi')


def _susun_ulang_antrean(buku):
    """Beri nomor antrean 1, 2, 3, ... ke semua reservasi berstatus Menunggu."""
    for nomor, r in enumerate(_antrean_menunggu(buku), start=1):
        if r.antrean != nomor:
            r.antrean = nomor
            r.save(update_fields=['antrean'])


def _siapkan(reservasi):
    """Ubah reservasi menjadi Siap diambil dan tentukan batas ambilnya."""
    reservasi.status = Reservasi.SIAP_DIAMBIL
    reservasi.antrean = 0
    reservasi.batas_ambil = timezone.now() + timedelta(days=BATAS_AMBIL_HARI)
    reservasi.save(update_fields=['status', 'antrean', 'batas_ambil'])


def _lepas_salinan(buku):
    """
    Satu eksemplar yang tadinya ditahan kini dilepas.
    Bila ada antrean, eksemplar langsung ditahan untuk antrean pertama.
    Bila tidak ada, stok tersedia ditambah 1.
    """
    berikutnya = _antrean_menunggu(buku).first()
    if berikutnya:
        _siapkan(berikutnya)
        _susun_ulang_antrean(buku)
        return berikutnya
    Buku.objects.filter(pk=buku.pk).update(jumlah_tersedia=F('jumlah_tersedia') + 1)
    return None


# ---------- Fungsi utama ----------

@transaction.atomic
def buat_reservasi(anggota, buku):
    """Anggota mengantre untuk buku yang stoknya habis."""
    buku = Buku.objects.select_for_update().get(pk=buku.pk)

    if anggota.status_aktif != 1:
        raise ReservasiError('Akun anggota tidak aktif.')

    if buku.jumlah_tersedia > 0:
        raise ReservasiError('Buku masih tersedia, silakan pinjam langsung.')

    if Reservasi.objects.filter(
        anggota=anggota, buku=buku, status__in=Reservasi.STATUS_AKTIF
    ).exists():
        raise ReservasiError('Anda sudah memiliki reservasi aktif untuk buku ini.')

    if Peminjaman.objects.filter(
        id_anggota=anggota, id_buku=buku, status_transaksi='dipinjam'
    ).exists():
        raise ReservasiError('Anda sedang meminjam buku ini.')
    
    nomor = _antrean_menunggu(buku).count() + 1
    return Reservasi.objects.create(
        anggota=anggota,
        buku=buku,
        status=Reservasi.MENUNGGU,
        antrean=nomor,
    )


@transaction.atomic
def batalkan_reservasi(reservasi):
    """Membatalkan reservasi yang masih aktif (Menunggu atau Siap diambil)."""
    reservasi = Reservasi.objects.select_for_update().get(pk=reservasi.pk)

    if reservasi.status not in Reservasi.STATUS_AKTIF:
        raise ReservasiError('Reservasi ini sudah tidak aktif.')

    sedang_ditahan = reservasi.status == Reservasi.SIAP_DIAMBIL
    reservasi.status = Reservasi.DIBATALKAN
    reservasi.antrean = 0
    reservasi.save(update_fields=['status', 'antrean'])

    if sedang_ditahan:
        _lepas_salinan(reservasi.buku)
    else:
        _susun_ulang_antrean(reservasi.buku)
    return reservasi


@transaction.atomic
def proses_pengembalian(buku):
    """
    HOOK PENGEMBALIAN. Dipanggil SETELAH kode pengembalian menambah jumlah_tersedia.
    Bila ada antrean, eksemplar yang baru kembali ditahan untuk antrean pertama
    (status jadi Siap diambil). Mengembalikan reservasi itu, atau None bila tidak ada antrean.
    """
    berikutnya = _antrean_menunggu(buku).first()
    if berikutnya is None:
        return None
    Buku.objects.filter(pk=buku.pk).update(jumlah_tersedia=F('jumlah_tersedia') - 1)
    _siapkan(berikutnya)
    _susun_ulang_antrean(buku)
    return berikutnya


@transaction.atomic
def selesaikan_reservasi(reservasi):
    """Anggota sudah mengambil bukunya. Stok tidak diubah (sudah ditahan sebelumnya)."""
    reservasi = Reservasi.objects.select_for_update().get(pk=reservasi.pk)

    if reservasi.status != Reservasi.SIAP_DIAMBIL:
        raise ReservasiError('Hanya reservasi berstatus Siap diambil yang bisa diselesaikan.')

    reservasi.status = Reservasi.SELESAI
    reservasi.save(update_fields=['status'])
    return reservasi


@transaction.atomic
def kedaluwarsakan_reservasi(sekarang=None):
    """
    Reservasi Siap diambil yang melewati batas_ambil menjadi Kedaluwarsa,
    lalu eksemplarnya dilepas ke antrean berikutnya. Mengembalikan jumlah yang diproses.
    """
    sekarang = sekarang or timezone.now()
    lewat = Reservasi.objects.select_for_update().filter(
        status=Reservasi.SIAP_DIAMBIL, batas_ambil__lt=sekarang
    )
    jumlah = 0
    for r in list(lewat):
        r.status = Reservasi.KEDALUWARSA
        r.save(update_fields=['status'])
        _lepas_salinan(r.buku)
        jumlah += 1
    return jumlah


def cek_ada_antrean(id_buku):
    """Dipakai fungsi perpanjangan: True bila ada anggota lain yang menunggu buku ini."""
    return Reservasi.objects.filter(
        buku_id=id_buku, status=Reservasi.MENUNGGU
    ).exists()