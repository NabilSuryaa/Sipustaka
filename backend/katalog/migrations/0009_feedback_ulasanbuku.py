import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('katalog', '0008_notifikasianggota')]

    operations = [
        migrations.CreateModel(
            name='Feedback',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kode_tiket', models.CharField(max_length=24, unique=True)),
                ('nama', models.CharField(blank=True, max_length=255)),
                ('email', models.EmailField(blank=True, max_length=255)),
                ('kategori', models.CharField(choices=[('umum', 'Layanan umum'), ('fitur', 'Fitur aplikasi'), ('pelayanan', 'Pelayanan'), ('perpustakaan', 'Fasilitas perpustakaan'), ('keluhan', 'Keluhan'), ('saran', 'Saran'), ('pinjam', 'Peminjaman'), ('pengembalian', 'Pengembalian')], default='umum', max_length=20)),
                ('pesan', models.TextField()),
                ('rating', models.PositiveSmallIntegerField(blank=True, null=True)),
                ('lampiran', models.FileField(blank=True, null=True, upload_to='feedback/')),
                ('anonim', models.BooleanField(default=False)),
                ('status', models.CharField(choices=[('baru', 'Baru'), ('diproses', 'Diproses'), ('menunggu', 'Menunggu balasan'), ('selesai', 'Selesai'), ('dibatalkan', 'Dibatalkan')], default='baru', max_length=20)),
                ('prioritas', models.CharField(choices=[('rendah', 'Rendah'), ('normal', 'Normal'), ('tinggi', 'Tinggi')], default='normal', max_length=10)),
                ('tanggapan_admin', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id_anggota', models.ForeignKey(blank=True, db_column='id_anggota', db_constraint=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='feedback', to='katalog.anggota')),
                ('id_buku', models.ForeignKey(blank=True, db_column='id_buku', db_constraint=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='feedback', to='katalog.buku')),
            ],
            options={'db_table': 'feedback', 'ordering': ('-created_at',)},
        ),
        migrations.CreateModel(
            name='UlasanBuku',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('rating', models.PositiveSmallIntegerField()),
                ('komentar', models.TextField()),
                ('terverifikasi', models.BooleanField(default=False)),
                ('status', models.CharField(choices=[('pending', 'Menunggu moderasi'), ('publik', 'Publik'), ('ditolak', 'Ditolak')], default='publik', max_length=10)),
                ('jumlah_laporan', models.PositiveIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('id_anggota', models.ForeignKey(db_column='id_anggota', db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name='ulasan_buku', to='katalog.anggota')),
                ('id_buku', models.ForeignKey(db_column='id_buku', db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name='ulasan_buku', to='katalog.buku')),
            ],
            options={'db_table': 'ulasan_buku', 'ordering': ('-created_at',)},
        ),
        migrations.AddConstraint(
            model_name='ulasanbuku',
            constraint=models.UniqueConstraint(fields=('id_anggota', 'id_buku'), name='unique_ulasan_anggota_buku'),
        ),
    ]
