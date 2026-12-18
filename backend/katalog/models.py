from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models

class Buku(models.Model):
    id_buku = models.AutoField(primary_key=True)
    kode_buku = models.CharField(max_length=50, unique=True, null=True, blank=True)
    isbn = models.CharField(max_length=20, unique=True, null=True, blank=True)
    judul = models.CharField(max_length=255)
    penulis = models.CharField(max_length=255, null=True, blank=True)
    kategori = models.CharField(max_length=100, null=True, blank=True)
    section = models.CharField(max_length=100, null=True, blank=True)
    lokasi_rak = models.CharField(max_length=100, null=True, blank=True)
    subjects = models.TextField(null=True, blank=True)
    deskripsi = models.TextField(null=True, blank=True)
    thumbnail = models.CharField(max_length=255, null=True, blank=True)
    times_borrowed = models.IntegerField(default=0)
    rating_angka = models.FloatField(null=True, blank=True)
    year_published = models.CharField(max_length=32, null=True, blank=True)
    last_borrowed_date = models.CharField(max_length=50, null=True, blank=True)
    ratings_count = models.CharField(max_length=50, null=True, blank=True)
    price = models.CharField(max_length=30, null=True, blank=True)
    language = models.CharField(max_length=10, null=True, blank=True)
    page_count = models.CharField(max_length=20, null=True, blank=True)
    dimensions = models.CharField(max_length=100, null=True, blank=True)
    jumlah_total = models.IntegerField(default=5)
    jumlah_tersedia = models.IntegerField(default=5)

    class Meta:
        db_table = 'buku'
        managed = False  # Menggunakan tabel dari schema.sql MySQL secara langsung

    def __str__(self):
        return f"{self.judul} ({self.penulis})"

class UsersManager(BaseUserManager):
    def create_user(self, username, password=None, **extra_fields):
        if not username:
            raise ValueError('Username wajib diisi.')
        user = self.model(username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault('role', 'administrator')
        return self.create_user(username, password, **extra_fields)


class Users(AbstractBaseUser):
    id_user = models.AutoField(primary_key=True)
    username = models.CharField(max_length=255, unique=True)
    password = models.CharField(max_length=255, db_column='password_hash')
    role = models.CharField(max_length=50, default='anggota')
    last_login = models.DateTimeField(null=True, blank=True, db_column='login_terakhir')
    created_at = models.DateTimeField(auto_now_add=True)
    must_change_password = models.BooleanField(default=False)

    objects = UsersManager()

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = []

    class Meta:
        db_table = 'users'
        managed = False

    @property
    def password_hash(self):
        return self.password

    @password_hash.setter
    def password_hash(self, value):
        self.password = value

    @property
    def login_terakhir(self):
        return self.last_login

    @login_terakhir.setter
    def login_terakhir(self, value):
        self.last_login = value

    @property
    def is_active(self):
        if self.role == 'anggota':
            return Anggota.objects.filter(id_user=self, status_aktif=1).exists()
        return True

    @property
    def is_staff(self):
        return self.role in {'pustakawan', 'administrator', 'kepala_perpustakaan'}

    @property
    def is_superuser(self):
        return self.role == 'administrator'

    def has_perm(self, perm, obj=None):
        return self.is_superuser

    def has_module_perms(self, app_label):
        return self.is_superuser

    def __str__(self):
        return self.username


class Anggota(models.Model):
    id_anggota = models.AutoField(primary_key=True)
    id_user = models.OneToOneField(Users, on_delete=models.CASCADE, db_column='id_user', null=True, blank=True)
    kode_anggota = models.CharField(max_length=50, unique=True)
    nama = models.CharField(max_length=255)
    jenis_anggota = models.CharField(max_length=50, null=True, blank=True)
    prodi_unit = models.CharField(max_length=100, null=True, blank=True)
    jenis_kelamin = models.CharField(max_length=20, null=True, blank=True)
    genre_favorit = models.CharField(max_length=255, null=True, blank=True)
    jumlah_kunjungan = models.PositiveIntegerField(default=0)
    jumlah_pinjaman = models.PositiveIntegerField(default=0)
    keterlambatan = models.PositiveIntegerField(default=0)
    pernah_dikenai_denda = models.BooleanField(default=False)
    kegiatan_terakhir = models.CharField(max_length=100, blank=True)
    email = models.CharField(max_length=255, null=True, blank=True)
    no_hp = models.CharField(max_length=20, null=True, blank=True)
    status_aktif = models.IntegerField(default=1)

    class Meta:
        db_table = 'anggota'
        managed = False

class Peminjaman(models.Model):
    id_peminjaman = models.AutoField(primary_key=True)
    kode_transaksi = models.CharField(max_length=50, unique=True)
    id_anggota = models.ForeignKey(Anggota, on_delete=models.CASCADE, db_column='id_anggota')
    id_buku = models.ForeignKey(Buku, on_delete=models.CASCADE, db_column='id_buku')
    tanggal_pinjam = models.DateField()
    tanggal_jatuh_tempo = models.DateField()
    tanggal_kembali = models.DateField(null=True, blank=True)
    jumlah_perpanjangan = models.PositiveSmallIntegerField(default=0)
    status_transaksi = models.CharField(max_length=50, default='dipinjam')
    denda = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)

    class Meta:
        db_table = 'peminjaman'
        managed = False


class PembayaranDenda(models.Model):
    id_pembayaran = models.AutoField(primary_key=True)
    id_peminjaman = models.OneToOneField(
        Peminjaman,
        on_delete=models.PROTECT,
        db_column='id_peminjaman',
        db_constraint=False,
        related_name='pembayaran_denda',
    )
    nominal = models.DecimalField(max_digits=10, decimal_places=2)
    tanggal_bayar = models.DateTimeField(auto_now_add=True)
    id_petugas = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = 'pembayaran_denda'


class PermintaanPeminjaman(models.Model):
    STATUS_CHOICES = (
        ('menunggu', 'Menunggu konfirmasi'),
        ('disetujui', 'Disetujui'),
        ('ditolak', 'Ditolak'),
        ('dibatalkan', 'Dibatalkan'),
    )

    id_permintaan = models.AutoField(primary_key=True)
    id_anggota = models.ForeignKey(
        Anggota,
        on_delete=models.CASCADE,
        db_column='id_anggota',
        db_constraint=False,
        related_name='permintaan_peminjaman',
    )
    id_buku = models.ForeignKey(
        Buku,
        on_delete=models.CASCADE,
        db_column='id_buku',
        db_constraint=False,
        related_name='permintaan_peminjaman',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='menunggu')
    requested_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'permintaan_peminjaman'
        ordering = ('requested_at', 'id_permintaan')


class RiwayatPeminjaman(models.Model):
    kode_sumber = models.CharField(max_length=32, unique=True)
    id_anggota = models.ForeignKey(
        Anggota,
        on_delete=models.CASCADE,
        db_column='id_anggota',
        db_constraint=False,
        related_name='riwayat_sumber',
    )
    id_buku = models.ForeignKey(
        Buku,
        on_delete=models.CASCADE,
        db_column='id_buku',
        db_constraint=False,
        related_name='riwayat_sumber',
    )
    tanggal_pinjam = models.DateField()

    class Meta:
        db_table = 'riwayat_peminjaman'
        ordering = ('tanggal_pinjam', 'id')


class LoginAttempt(models.Model):
    user = models.OneToOneField(
        Users,
        on_delete=models.CASCADE,
        db_constraint=False,
        related_name='login_attempt',
    )
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'login_attempts'


class PasswordResetRequest(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Menunggu'),
        ('processed', 'Diproses'),
    )

    identifier = models.CharField(max_length=255)
    requested_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')

    class Meta:
        db_table = 'password_reset_requests'
        ordering = ('-requested_at',)

    def __str__(self):
        return f'{self.identifier} ({self.get_status_display()})'


class KonfigurasiSistem(models.Model):
    lama_pinjam_hari = models.PositiveSmallIntegerField(default=7)
    maksimal_buku_per_anggota = models.PositiveSmallIntegerField(default=3)
    batas_reservasi_diambil_hari = models.PositiveSmallIntegerField(default=3)
    denda_per_hari = models.PositiveIntegerField(default=1000)
    batas_denda_per_buku = models.PositiveIntegerField(default=50000)
    pengingat_sebelum_jatuh_tempo_hari = models.PositiveSmallIntegerField(default=2)
    email_pengingat = models.BooleanField(default=False)
    notifikasi_dalam_aplikasi = models.BooleanField(default=True)
    notifikasi_reservasi = models.BooleanField(default=True)
    jumlah_rekomendasi = models.PositiveSmallIntegerField(default=5)
    minimal_riwayat_pinjaman = models.PositiveSmallIntegerField(default=2)
    populer_jika_riwayat_kurang = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = 'konfigurasi_sistem'

    def __str__(self):
        return 'Konfigurasi SIPUSTAKA'


class LogAktivitas(models.Model):
    id_user = models.IntegerField(null=True, blank=True)
    username = models.CharField(max_length=255, blank=True)
    role = models.CharField(max_length=50, blank=True)
    kategori = models.CharField(max_length=50)
    tindakan = models.CharField(max_length=100)
    detail = models.TextField(blank=True)
    ip_address = models.CharField(max_length=45, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'log_aktivitas'
        ordering = ('-created_at',)

    def __str__(self):
        return f'{self.kategori}: {self.tindakan} ({self.username or "anonim"})'


class NotifikasiAnggota(models.Model):
    KATEGORI_CHOICES = (
        ('peminjaman', 'Peminjaman'),
        ('reservasi', 'Reservasi'),
        ('denda', 'Denda'),
    )

    id_notifikasi = models.AutoField(primary_key=True)
    id_anggota = models.ForeignKey(
        Anggota,
        on_delete=models.CASCADE,
        db_column='id_anggota',
        db_constraint=False,
        related_name='notifikasi',
    )
    kategori = models.CharField(max_length=20, choices=KATEGORI_CHOICES)
    judul = models.CharField(max_length=160)
    pesan = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notifikasi_anggota'
        ordering = ('-created_at', '-id_notifikasi')

    def __str__(self):
        return f'{self.judul} ({self.id_anggota})'


class Reservasi(models.Model):
    STATUS_CHOICES = (
        ('menunggu', 'Menunggu buku kembali'),
        ('siap_diambil', 'Siap diambil'),
        ('selesai', 'Selesai'),
        ('dibatalkan', 'Dibatalkan'),
        ('kedaluwarsa', 'Kedaluwarsa'),
    )

    id_reservasi = models.AutoField(primary_key=True)
    id_anggota = models.ForeignKey(
        Anggota,
        on_delete=models.CASCADE,
        db_column='id_anggota',
        db_constraint=False,
        related_name='reservasi',
    )
    id_buku = models.ForeignKey(
        Buku,
        on_delete=models.CASCADE,
        db_column='id_buku',
        db_constraint=False,
        related_name='reservasi',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='menunggu')
    requested_at = models.DateTimeField(auto_now_add=True)
    pickup_deadline = models.DateField(null=True, blank=True)
    completed_at = models.DateField(null=True, blank=True)

    class Meta:
        db_table = 'reservasi'
        ordering = ('requested_at', 'id_reservasi')

    def __str__(self):
        return f'Reservasi {self.id_reservasi} - {self.id_buku}'


class Feedback(models.Model):
    KATEGORI_CHOICES = (
        ('umum', 'Layanan umum'),
        ('fitur', 'Fitur aplikasi'),
        ('pelayanan', 'Pelayanan'),
        ('perpustakaan', 'Fasilitas perpustakaan'),
        ('keluhan', 'Keluhan'),
        ('saran', 'Saran'),
        ('pinjam', 'Peminjaman'),
        ('pengembalian', 'Pengembalian'),
    )
    STATUS_CHOICES = (
        ('baru', 'Baru'),
        ('diproses', 'Diproses'),
        ('menunggu', 'Menunggu balasan'),
        ('selesai', 'Selesai'),
        ('dibatalkan', 'Dibatalkan'),
    )
    PRIORITAS_CHOICES = (
        ('rendah', 'Rendah'),
        ('normal', 'Normal'),
        ('tinggi', 'Tinggi'),
    )

    kode_tiket = models.CharField(max_length=24, unique=True)
    id_anggota = models.ForeignKey(
        Anggota, on_delete=models.SET_NULL, db_column='id_anggota',
        db_constraint=False, null=True, blank=True, related_name='feedback',
    )
    id_buku = models.ForeignKey(
        Buku, on_delete=models.SET_NULL, db_column='id_buku',
        db_constraint=False, null=True, blank=True, related_name='feedback',
    )
    nama = models.CharField(max_length=255, blank=True)
    email = models.EmailField(max_length=255, blank=True)
    kategori = models.CharField(max_length=20, choices=KATEGORI_CHOICES, default='umum')
    pesan = models.TextField()
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    lampiran = models.FileField(upload_to='feedback/', null=True, blank=True)
    anonim = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='baru')
    prioritas = models.CharField(max_length=10, choices=PRIORITAS_CHOICES, default='normal')
    tanggapan_admin = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'feedback'
        ordering = ('-created_at',)

    def __str__(self):
        return f'{self.kode_tiket} - {self.get_status_display()}'


class UlasanBuku(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Menunggu moderasi'),
        ('publik', 'Publik'),
        ('ditolak', 'Ditolak'),
    )

    id_anggota = models.ForeignKey(
        Anggota, on_delete=models.CASCADE, db_column='id_anggota',
        db_constraint=False, related_name='ulasan_buku',
    )
    id_buku = models.ForeignKey(
        Buku, on_delete=models.CASCADE, db_column='id_buku',
        db_constraint=False, related_name='ulasan_buku',
    )
    rating = models.PositiveSmallIntegerField()
    komentar = models.TextField()
    terverifikasi = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='publik')
    jumlah_laporan = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ulasan_buku'
        ordering = ('-created_at',)
        constraints = [
            models.UniqueConstraint(fields=('id_anggota', 'id_buku'), name='unique_ulasan_anggota_buku'),
        ]

    def __str__(self):
        return f'{self.id_buku.judul}: {self.rating}/5'