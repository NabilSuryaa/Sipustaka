import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('katalog', '0006_riwayatpeminjaman'),
    ]

    operations = [
        migrations.CreateModel(
            name='PermintaanPeminjaman',
            fields=[
                ('id_permintaan', models.AutoField(primary_key=True, serialize=False)),
                ('status', models.CharField(choices=[('menunggu', 'Menunggu konfirmasi'), ('disetujui', 'Disetujui'), ('ditolak', 'Ditolak'), ('dibatalkan', 'Dibatalkan')], default='menunggu', max_length=20)),
                ('requested_at', models.DateTimeField(auto_now_add=True)),
                ('processed_at', models.DateTimeField(blank=True, null=True)),
                ('id_anggota', models.ForeignKey(db_column='id_anggota', db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name='permintaan_peminjaman', to='katalog.anggota')),
                ('id_buku', models.ForeignKey(db_column='id_buku', db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name='permintaan_peminjaman', to='katalog.buku')),
            ],
            options={
                'db_table': 'permintaan_peminjaman',
                'ordering': ('requested_at', 'id_permintaan'),
            },
        ),
    ]
