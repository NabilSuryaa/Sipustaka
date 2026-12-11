from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from katalog.models import Anggota, Buku, Peminjaman, RiwayatPeminjaman


class LibraryDataImportTests(TestCase):
    def test_import_loads_source_data_and_is_idempotent(self):
        call_command('import_library_data', stdout=StringIO())
        call_command('import_library_data', stdout=StringIO())

        self.assertEqual(
            Buku.objects.filter(kode_buku__startswith='SIP-B-').count(),
            2087,
        )
        self.assertEqual(
            Buku.objects.get(
                judul='Mishneh Torah (Codification of Talmudic laws)'
            ).year_published,
            '15th century',
        )
        self.assertEqual(
            Anggota.objects.filter(kode_anggota__startswith='DATA-M-').count(),
            500,
        )
        self.assertEqual(
            RiwayatPeminjaman.objects.filter(kode_sumber__startswith='DATA-H-').count(),
            5983,
        )
        self.assertEqual(Peminjaman.objects.count(), 0)
        history = RiwayatPeminjaman.objects.select_related(
            'id_anggota',
            'id_buku',
        ).first()
        self.assertTrue(history.id_anggota.kode_anggota.startswith('DATA-M-'))
        self.assertTrue(history.id_buku.kode_buku.startswith('SIP-B-'))
