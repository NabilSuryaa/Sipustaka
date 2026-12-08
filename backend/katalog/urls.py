from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('login/', views.login_view, name='login'),
    path('daftar/', views.daftar_anggota, name='daftar_anggota'),
    path('logout/', views.logout_view, name='logout'),
    path('lupa-kata-sandi/', views.password_reset_request, name='password_reset_request'),
    path(
        'reset-kata-sandi/<uidb64>/<token>/',
        views.password_reset_confirm,
        name='password_reset_confirm',
    ),
    path('dashboard/anggota/', views.AnggotaDashboardView.as_view(), name='dashboard_anggota'),
    path('dashboard/pustakawan/', views.PustakawanDashboardView.as_view(), name='dashboard_pustakawan'),
    path('dashboard/administrator/', views.AdministratorDashboardView.as_view(), name='dashboard_administrator'),
    path('dashboard/kepala-perpustakaan/', views.KepalaPerpustakaanDashboardView.as_view(), name='dashboard_kepala_perpustakaan'),
    path('cari-buku/', views.cari_buku, name='cari_buku'),
    path('buku/<int:id_buku>/', views.detail_buku, name='detail_buku'),
    path('buku/<int:id_buku>/ajukan-peminjaman/', views.ajukan_peminjaman, name='ajukan_peminjaman'),
    path('buku/<int:id_buku>/reservasi/', views.reservasi_buku, name='reservasi_buku'),
    path('permintaan-peminjaman/<int:id_permintaan>/proses/', views.proses_permintaan_peminjaman, name='proses_permintaan_peminjaman'),
    path('permintaan-peminjaman/<int:id_permintaan>/tolak/', views.tolak_permintaan_peminjaman, name='tolak_permintaan_peminjaman'),
    path('permintaan-peminjaman/<int:id_permintaan>/batalkan/', views.batalkan_permintaan_peminjaman, name='batalkan_permintaan_peminjaman'),
    path('reservasi/kelola/', views.kelola_reservasi, name='kelola_reservasi'),
    path('reservasi/<int:id_reservasi>/batalkan/', views.batalkan_reservasi, name='batalkan_reservasi'),
    path('rekomendasi/', views.rekomendasi_buku, name='rekomendasi_buku'),
    path('pinjaman-saya/', views.pinjaman_saya, name='pinjaman_saya'),
    path('notifikasi/', views.notifikasi_anggota, name='notifikasi_anggota'),
    path('profil/', views.profil_anggota, name='profil_anggota'),
    path('transaksi/', views.kelola_transaksi, name='kelola_transaksi'),
    path('transaksi/pinjam/', views.proses_peminjaman, name='proses_peminjaman'),
    path('transaksi/<int:id_peminjaman>/kembali/', views.proses_pengembalian, name='proses_pengembalian'),
    path('pengguna/', views.kelola_pengguna, name='kelola_pengguna'),
    path('pengguna/<int:id_user>/peran/', views.ubah_peran_pengguna, name='ubah_peran_pengguna'),
    path('permintaan-reset/', views.permintaan_reset, name='permintaan_reset'),
    path('permintaan-reset/<int:id_request>/selesai/', views.tandai_reset_diproses, name='tandai_reset_diproses'),
    path('pengaturan/', views.konfigurasi_sistem, name='konfigurasi_sistem'),
    path('aktivitas/', views.log_aktivitas, name='log_aktivitas'),
    path('aktivitas/ekspor-csv/', views.ekspor_log_aktivitas, name='ekspor_log_aktivitas'),

    # FR002 — Kelola Data Buku
    path('kelola-buku/', views.kelola_buku, name='kelola_buku'),
    path('kelola-buku/tambah/', views.tambah_buku, name='tambah_buku'),
    path('kelola-buku/edit/<int:id_buku>/', views.edit_buku, name='edit_buku'),
    path('kelola-buku/hapus/<int:id_buku>/', views.hapus_buku, name='hapus_buku'),
    path('kelola-buku/impor-csv/', views.impor_buku_csv, name='impor_buku_csv'),

    # FR004 — Kelola Data Anggota
    path('kelola-anggota/', views.kelola_anggota, name='kelola_anggota'),
    path('kelola-anggota/tambah/', views.tambah_anggota, name='tambah_anggota'),
    path('kelola-anggota/edit/<int:id_anggota>/', views.edit_anggota, name='edit_anggota'),
    path('kelola-anggota/status/<int:id_anggota>/', views.toggle_status_anggota, name='toggle_status_anggota'),

    # FR010 — Laporan dan Statistik
    path('laporan/', views.dashboard_laporan, name='dashboard_laporan'),
    path('laporan/ekspor-csv/', views.ekspor_laporan_csv, name='ekspor_laporan_csv'),
    path('laporan-operasional/', views.laporan_operasional, name='laporan_operasional'),
]