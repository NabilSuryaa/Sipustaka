from django.db import models
from django.utils import timezone

# Batas ambil: berapa hari anggota punya waktu mengambil buku
# setelah status reservasi menjadi "Siap diambil".
# NILAI SEMENTARA, menunggu jawaban Nabil. Cukup ubah angka ini.
BATAS_AMBIL_HARI = 2


class Reservasi(models.Model):
    MENUNGGU = 'Menunggu'
    SIAP_DIAMBIL = 'Siap diambil'
    SELESAI = 'Selesai'
    DIBATALKAN = 'Dibatalkan'
    KEDALUWARSA = 'Kedaluwarsa'

    PILIHAN_STATUS = [
        (MENUNGGU, 'Menunggu'),
        (SIAP_DIAMBIL, 'Siap diambil'),
        (SELESAI, 'Selesai'),
        (DIBATALKAN, 'Dibatalkan'),
        (KEDALUWARSA, 'Kedaluwarsa'),
    ]

    # Status yang dianggap "masih aktif" (sedang ada di antrean)
    STATUS_AKTIF = [MENUNGGU, SIAP_DIAMBIL]

    id_reservasi = models.AutoField(primary_key=True)
    anggota = models.ForeignKey(
        'katalog.Anggota',
        on_delete=models.CASCADE,
        db_column='id_anggota',
        related_name='reservasi',
    )
    buku = models.ForeignKey(
        'katalog.Buku',
        on_delete=models.CASCADE,
        db_column='id_buku',
        related_name='reservasi',
    )
    tanggal_reservasi = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=20,
        choices=PILIHAN_STATUS,
        default=MENUNGGU,
    )
    batas_ambil = models.DateTimeField(null=True, blank=True)
    antrean = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'reservasi'
        ordering = ['tanggal_reservasi']
        constraints = [
            # Satu anggota hanya boleh punya satu reservasi AKTIF per buku
            models.UniqueConstraint(
                fields=['anggota', 'buku'],
                condition=models.Q(status__in=['Menunggu', 'Siap diambil']),
                name='unik_reservasi_aktif_per_anggota_buku',
            ),
        ]

    def __str__(self):
        return f"Reservasi #{self.id_reservasi} - {self.anggota} - {self.buku} ({self.status})"