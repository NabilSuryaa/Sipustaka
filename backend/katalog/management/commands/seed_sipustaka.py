from datetime import timedelta
import pandas as pd
from django.core.management.base import BaseCommand
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from pathlib import Path
from katalog.models import Buku, Users, Anggota, Peminjaman

class Command(BaseCommand):
    help = 'Sinkronisasi data/buku_bersih.csv (id 1-2049) dan data/riwayat_peminjaman.csv (anggota 1-469) ke database Django'

    def handle(self, *args, **options):
        base_data = Path(__file__).resolve().parents[4] / 'data'
        file_buku = base_data / 'buku_bersih.csv'
        file_pinjam = base_data / 'riwayat_peminjaman.csv'

        self.stdout.write('Mengimpor data buku dari buku_bersih.csv...')
        df_buku = pd.read_csv(file_buku).fillna({'penulis': '', 'kategori': 'Umum', 'section': '', 'subjects': '', 'times_borrowed': 0, 'year_published': ''})
        with transaction.atomic():
            for _, row in df_buku.iterrows():
                Buku.objects.update_or_create(
                    id_buku=int(row['id_buku']),
                    defaults={
                        'kode_buku': f"BK-{int(row['id_buku']):04d}",
                        'judul': str(row['judul']).strip(),
                        'penulis': str(row['penulis']).strip(),
                        'kategori': str(row['kategori']).strip(),
                        'section': str(row['section']).strip(),
                        'subjects': str(row['subjects']).strip(),
                        'times_borrowed': int(float(row['times_borrowed'])) if pd.notna(row['times_borrowed']) else 0,
                        'rating_angka': float(row['rating_angka']) if pd.notna(row['rating_angka']) else None,
                        'year_published': str(row['year_published']).replace('.0', '').strip(),
                        'jumlah_total': 5,
                        'jumlah_tersedia': 5,
                    }
                )
        self.stdout.write(self.style.SUCCESS(f'Selesai impor {Buku.objects.count()} buku (ID 1-{Buku.objects.count()}).'))

        self.stdout.write('Mengimpor anggota (1-469) dan riwayat peminjaman dari riwayat_peminjaman.csv...')
        df_pinjam = pd.read_csv(file_pinjam)
        max_anggota = int(df_pinjam['id_anggota'].max())
        with transaction.atomic():
            for id_ang in range(1, max_anggota + 1):
                kode = f"AGT-{id_ang:04d}"
                user_obj, _ = Users.objects.get_or_create(
                    username=kode,
                    defaults={'password_hash': make_password(None), 'role': 'anggota'}
                )
                if check_password(kode, user_obj.password):
                    user_obj.set_unusable_password()
                    user_obj.save(update_fields=('password',))
                Anggota.objects.update_or_create(
                    id_anggota=id_ang,
                    defaults={
                        'id_user': user_obj,
                        'kode_anggota': kode,
                        'nama': f'Anggota Perpustakaan {id_ang}',
                        'jenis_anggota': 'Mahasiswa',
                        'status_aktif': 1,
                    }
                )

            Peminjaman.objects.all().delete()
            transaksi_bulk = []
            for idx, row in df_pinjam.iterrows():
                tgl_pinjam = pd.to_datetime(row['tanggal_pinjam']).date()
                transaksi_bulk.append(Peminjaman(
                    kode_transaksi=f"TRX-{idx + 1:05d}",
                    id_anggota_id=int(row['id_anggota']),
                    id_buku_id=int(row['id_buku']),
                    tanggal_pinjam=tgl_pinjam,
                    tanggal_jatuh_tempo=tgl_pinjam + timedelta(days=7),
                    tanggal_kembali=tgl_pinjam + timedelta(days=5),
                    status_transaksi='dikembalikan',
                ))
            Peminjaman.objects.bulk_create(transaksi_bulk, batch_size=500)
        self.stdout.write(self.style.SUCCESS(f'Selesai impor {Anggota.objects.count()} anggota dan {Peminjaman.objects.count()} riwayat peminjaman.'))
