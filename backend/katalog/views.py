import base64
import logging
import pandas as pd
import csv
import json
import binascii
from io import BytesIO
from smtplib import SMTPException
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import qrcode
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.paginator import Paginator
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.db.models import Count, Sum, Avg
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from .auth_backends import MemberAuthenticationBackend
from .decorators import RoleRequiredMixin, role_required
from .forms import (
    LoginForm,
    AdminSetPasswordForm,
    MemberRegistrationForm,
    PasswordResetConfirmForm,
    PasswordResetRequestForm,
    StaffAccountForm,
)
from .models import (
    Anggota,
    Buku,
    KonfigurasiSistem,
    LoginAttempt,
    LogAktivitas,
    NotifikasiAnggota,
    PasswordResetRequest,
    Peminjaman,
    PembayaranDenda,
    PermintaanPeminjaman,
    Reservasi,
    Users,
    Feedback,
    UlasanBuku,
)
from .tokens import password_reset_token


logger = logging.getLogger(__name__)
LOGIN_BACKEND = 'katalog.auth_backends.MemberAuthenticationBackend'
ROLE_DASHBOARDS = {
    'anggota': 'dashboard_anggota',
    'pustakawan': 'dashboard_pustakawan',
    'administrator': 'dashboard_administrator',
    'kepala_perpustakaan': 'dashboard_kepala_perpustakaan',
}


def _log_activity(request, category, action, detail=''):
    user = request.user if request.user.is_authenticated else None
    LogAktivitas.objects.create(
        id_user=user.pk if user else None,
        username=user.username if user else '',
        role=user.role if user else '',
        kategori=category,
        tindakan=action,
        detail=detail,
        ip_address=request.META.get('REMOTE_ADDR', ''),
    )


def _buat_notifikasi_anggota(anggota, kategori, judul, pesan):
    konfigurasi = KonfigurasiSistem.objects.get_or_create(pk=1)[0]
    if not konfigurasi.notifikasi_dalam_aplikasi:
        return
    if kategori == 'reservasi' and not konfigurasi.notifikasi_reservasi:
        return
    NotifikasiAnggota.objects.create(
        id_anggota=anggota,
        kategori=kategori,
        judul=judul,
        pesan=pesan,
    )


def _dashboard_url(user):
    return reverse(ROLE_DASHBOARDS[user.role])


def _member_for_password_reset(user):
    member = Anggota.objects.filter(
        id_user=user,
        status_aktif=1,
    ).first()
    if member and member.email and member.email.strip():
        return member
    return None


def _password_reset_account(identifier):
    username_matches = list(Users.objects.filter(username__iexact=identifier)[:2])
    if len(username_matches) > 1:
        return None, None
    if username_matches:
        user = username_matches[0]
        if user.role != 'anggota':
            return None, None
        member = Anggota.objects.filter(
            id_user=user,
            status_aktif=1,
        ).first()
        return (user, member) if member else (None, None)

    members = list(
        Anggota.objects.filter(
            Q(kode_anggota__iexact=identifier) | Q(email__iexact=identifier),
            id_user__isnull=False,
            status_aktif=1,
        ).select_related('id_user')[:2]
    )
    if len(members) != 1:
        return None, None
    member = members[0]
    user = member.id_user
    if user.role != 'anggota':
        return None, None
    return user, member


def _password_reset_member_for_admin(identifier):
    user, member = _password_reset_account(identifier)
    if member:
        return member
    if Users.objects.filter(username__iexact=identifier).exists():
        return None

    members = list(
        Anggota.objects.filter(status_aktif=1).filter(
            Q(kode_anggota__iexact=identifier)
            | Q(email__iexact=identifier)
            | Q(nama__iexact=identifier)
        ).select_related('id_user')[:2]
    )
    if len(members) != 1:
        return None
    member = members[0]
    if member.id_user and member.id_user.role != 'anggota':
        return None
    return member


def _password_reset_target(identifier):
    user, member = _password_reset_account(identifier)
    if not user or not member or not member.email or not member.email.strip():
        return None, None
    return user, member


def _email_backend_error():
    console_backend = 'django.core.mail.backends.console.EmailBackend'
    if (
        settings.EMAIL_BACKEND == console_backend
        and (settings.RAILWAY_DEPLOYMENT or not settings.DEBUG)
    ):
        return 'The console email backend cannot deliver messages in production.'
    if (
        settings.EMAIL_BACKEND == 'django.core.mail.backends.smtp.EmailBackend'
        and not settings.EMAIL_HOST.strip()
    ):
        return 'EMAIL_HOST is not configured.'
    return ''


def _email_delivery_notice(recipient):
    if settings.EMAIL_BACKEND == 'django.core.mail.backends.console.EmailBackend':
        return (
            f'Email untuk "{recipient}" tidak dikirim ke Inbox; isi email dicetak '
            'di terminal yang menjalankan server lokal.'
        )
    return f'Email berhasil dikirim ke "{recipient}".'


def _send_account_email(subject, message, recipient, log_context):
    configuration_error = _email_backend_error()
    if configuration_error:
        logger.error('%s: %s', log_context, configuration_error)
        return False

    try:
        sent = send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [recipient],
            fail_silently=False,
        )
    except (SMTPException, OSError):
        logger.exception('%s', log_context)
        return False
    if not sent:
        logger.error('%s: email backend did not send a message.', log_context)
        return False
    return True


def _send_password_reset_email(request, user, member):
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    reset_url = request.build_absolute_uri(reverse(
        'password_reset_confirm',
        kwargs={
            'uidb64': uidb64,
            'token': password_reset_token.make_token(user),
        },
    ))
    message = (
        'Untuk mengatur ulang kata sandi SIPUSTAKA, buka tautan berikut:\n\n'
        f'{reset_url}\n\n'
        'Tautan ini hanya dapat digunakan sekali dan berlaku selama 3 hari. '
        'Jika Anda tidak meminta reset kata sandi, abaikan email ini.'
    )
    return _send_account_email(
        'Reset kata sandi SIPUSTAKA',
        message,
        member.email.strip(),
        'Password reset email delivery failed',
    )


def _send_temporary_password_email(request, user, member, temporary_password):
    login_url = request.build_absolute_uri(reverse('login'))
    message = (
        'Administrator SIPUSTAKA mengatur sandi sementara untuk akun Anda.\n\n'
        f'Username: {user.username}\n'
        f'Sandi sementara: {temporary_password}\n'
        f'Halaman masuk: {login_url}\n\n'
        'Demi keamanan, Anda wajib mengganti sandi ini setelah masuk. '
        'Jangan bagikan sandi sementara ini kepada siapa pun.'
    )
    return _send_account_email(
        'Sandi sementara akun SIPUSTAKA',
        message,
        member.email.strip(),
        'Temporary password email delivery failed',
    )


def _mark_reset_requests_processed(identifier):
    PasswordResetRequest.objects.filter(
        identifier__iexact=identifier,
        status='pending',
    ).update(status='processed')


def _reset_user_from_uid(uidb64):
    try:
        user_id = force_str(urlsafe_base64_decode(uidb64))
        return Users.objects.get(pk=user_id, role='anggota')
    except (binascii.Error, TypeError, ValueError, OverflowError, Users.DoesNotExist):
        return None


def _authenticate_candidate(request, backend, candidate, identifier, password):
    now = timezone.now()
    with transaction.atomic():
        attempt, _ = LoginAttempt.objects.select_for_update().get_or_create(user=candidate)
        if attempt.locked_until and attempt.locked_until > now:
            return None, 'Akun dikunci sementara. Silakan coba lagi setelah 15 menit.'
        if attempt.locked_until and attempt.locked_until <= now:
            attempt.failed_attempts = 0
            attempt.locked_until = None

        user = backend.authenticate(request, identifier=identifier, password=password)
        if user is None:
            attempt.failed_attempts += 1
            if attempt.failed_attempts >= 3:
                attempt.locked_until = now + timedelta(minutes=15)
                error = 'Akun dikunci sementara. Silakan coba lagi setelah 15 menit.'
            else:
                error = 'NIM atau kata sandi tidak cocok.'
            attempt.save(update_fields=('failed_attempts', 'locked_until'))
            return None, error

        attempt.failed_attempts = 0
        attempt.locked_until = None
        attempt.save(update_fields=('failed_attempts', 'locked_until'))
    return user, ''


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_dashboard_url(request.user))

    form = LoginForm(request.POST or None)
    error_message = ''
    if request.method == 'POST' and form.is_valid():
        identifier = form.cleaned_data['identifier']
        password = form.cleaned_data['password']
        backend = MemberAuthenticationBackend()
        candidate = backend.get_candidate(identifier)

        if candidate is not None and not candidate.is_active:
            error_message = 'Akun Anda tidak aktif. Hubungi administrator.'
        elif candidate is not None:
            user, error_message = _authenticate_candidate(
                request,
                backend,
                candidate,
                identifier,
                password,
            )
            if user is not None:
                login(request, user, backend=LOGIN_BACKEND)
                _log_activity(request, 'Login', 'Berhasil masuk')
                if user.must_change_password:
                    messages.warning(
                        request,
                        'Sandi sementara harus diganti sebelum menggunakan aplikasi.',
                    )
                    return redirect('profil_anggota')
                return redirect(_dashboard_url(user))
        else:
            error_message = 'Username, NIM/NIP, atau kata sandi tidak cocok.'

    if request.method == 'POST' and error_message:
        _log_activity(request, 'Login', 'Gagal masuk', form.cleaned_data.get('identifier', ''))

    return render(request, 'katalog/login.html', {
        'form': form,
        'error_message': error_message,
    })


@require_POST
def logout_view(request):
    logout(request)
    return redirect('login')


def daftar_anggota(request):
    if request.user.is_authenticated:
        return redirect(_dashboard_url(request.user))

    form = MemberRegistrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            user = form.save()
        login(request, user, backend=LOGIN_BACKEND)
        _log_activity(request, 'Akun', 'Mendaftar sebagai anggota')
        messages.success(request, 'Akun berhasil dibuat. Selamat datang di SIPUSTAKA!')
        return redirect(_dashboard_url(user))
    return render(request, 'katalog/daftar_anggota.html', {'form': form})


def password_reset_request(request):
    form = PasswordResetRequestForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        email = form.cleaned_data['email'].strip()
        members = list(
            Anggota.objects.filter(
                email__iexact=email,
                id_user__isnull=False,
                status_aktif=1,
            ).select_related('id_user')[:2]
        )
        if len(members) == 1 and members[0].id_user.role == 'anggota':
            reset_request = PasswordResetRequest.objects.create(identifier=email)
            if not _send_password_reset_email(request, members[0].id_user, members[0]):
                messages.error(
                    request,
                    'Tautan reset belum dapat dikirim. Silakan hubungi petugas.',
                )
            else:
                reset_request.status = 'processed'
                reset_request.save(update_fields=('status',))
                messages.success(
                    request,
                    'Jika email terdaftar pada akun anggota aktif, tautan reset akan dikirim. '
                    'Jika tidak menerima email atau tidak dapat mengaksesnya, hubungi petugas.',
                )
        else:
            messages.success(
                request,
                'Jika email terdaftar pada akun anggota aktif, tautan reset akan dikirim. '
                'Jika tidak menerima email atau tidak dapat mengaksesnya, hubungi petugas.',
            )
        _log_activity(
            request,
            'Akun',
            'Meminta tautan reset kata sandi',
        )
        return redirect('password_reset_request')
    return render(request, 'katalog/password_reset_request.html', {'form': form})


def password_reset_confirm(request, uidb64, token):
    user = _reset_user_from_uid(uidb64)
    member = _member_for_password_reset(user) if user else None
    if (
        user is None
        or member is None
        or not password_reset_token.check_token(user, token)
    ):
        return render(request, 'katalog/password_reset_invalid.html', status=400)

    form = PasswordResetConfirmForm(request.POST or None, user=user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        _log_activity(request, 'Akun', 'Mengatur ulang kata sandi')
        messages.success(request, 'Kata sandi berhasil diubah. Silakan masuk.')
        return redirect('login')
    return render(request, 'katalog/password_reset_confirm.html', {'form': form})


@role_required(*ROLE_DASHBOARDS.keys())
def dashboard(request):
    return redirect(_dashboard_url(request.user))


class RoleDashboardView(RoleRequiredMixin, TemplateView):
    template_name = 'katalog/dashboard.html'
    allowed_roles = ()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['role_label'] = self.role_label
        if self.role_label == 'Anggota':
            anggota = Anggota.objects.filter(id_user=self.request.user).first()
            context['anggota'] = anggota
            context['total_pinjaman_aktif'] = 0
            context['total_denda_anggota'] = 0
            context['total_reservasi_aktif'] = 0
            context['peminjaman_aktif'] = []
            context['jatuh_tempo_terdekat'] = None
            context['buku_populer'] = Buku.objects.order_by('-times_borrowed')[:4]

            if anggota is not None:
                context['total_reservasi_aktif'] = Reservasi.objects.filter(
                    id_anggota=anggota,
                    status__in=('menunggu', 'siap_diambil'),
                ).count()
                pinjaman = (
                    Peminjaman.objects
                    .filter(id_anggota=anggota, status_transaksi='dipinjam')
                    .select_related('id_buku')
                    .order_by('tanggal_jatuh_tempo', 'id_peminjaman')
                )
                context['total_pinjaman_aktif'] = pinjaman.count()
                context['peminjaman_aktif'] = pinjaman[:5]
                context['jatuh_tempo_terdekat'] = pinjaman.first()
                context['total_denda_anggota'] = (
                    Peminjaman.objects
                    .filter(id_anggota=anggota)
                    .aggregate(total=Sum('denda'))['total'] or 0
                )
        else:
            context['total_judul_buku'] = Buku.objects.count()
            context['total_eksemplar'] = (
                Buku.objects.aggregate(total=Sum('jumlah_total'))['total'] or 0
            )
            context['total_anggota_aktif'] = Anggota.objects.filter(status_aktif=1).count()
            context['total_pinjaman_aktif'] = Peminjaman.objects.filter(
                status_transaksi='dipinjam',
            ).count()
            context['total_pinjaman_terlambat'] = Peminjaman.objects.filter(
                status_transaksi='terlambat',
            ).count()
            context['buku_populer'] = Buku.objects.order_by('-times_borrowed')[:5]
        return context


class AnggotaDashboardView(RoleDashboardView):
    allowed_roles = ('anggota',)
    role_label = 'Anggota'


class PustakawanDashboardView(RoleDashboardView):
    allowed_roles = ('pustakawan',)
    role_label = 'Pustakawan'


class AdministratorDashboardView(RoleDashboardView):
    allowed_roles = ('administrator',)
    role_label = 'Administrator'


class KepalaPerpustakaanDashboardView(RoleDashboardView):
    allowed_roles = ('kepala_perpustakaan',)
    role_label = 'Kepala Perpustakaan'


def permission_denied(request, exception=None):
    return render(request, '403.html', status=403)


def page_not_found(request, exception=None):
    return render(request, '404.html', status=404)


def server_error(request):
    return render(request, '500.html', status=500)


@role_required('anggota')
def cari_buku(request):
    query = request.GET.get('q', '').strip()
    kategori = request.GET.get('kategori', '').strip()
    status = request.GET.get('status', 'semua')
    if status not in {'semua', 'tersedia', 'dipinjam'}:
        status = 'semua'
    if query:
        _log_activity(request, 'Buku', 'Mencari buku', query)

    buku_list = Buku.objects.all()
    if query:
        buku_list = buku_list.filter(
            Q(judul__icontains=query) | Q(penulis__icontains=query)
        )
    if kategori:
        buku_list = buku_list.filter(kategori=kategori)
    if status == 'tersedia':
        buku_list = buku_list.filter(jumlah_tersedia__gt=0)
    elif status == 'dipinjam':
        buku_list = buku_list.filter(jumlah_tersedia=0)

    buku_list = buku_list.order_by('judul', 'id_buku')
    paginator = Paginator(buku_list, 8)
    page_obj = paginator.get_page(request.GET.get('page'))
    reserved_book_ids = set(
        Reservasi.objects
        .filter(
            id_buku_id__in=[buku.id_buku for buku in page_obj],
            status__in=('menunggu', 'siap_diambil'),
        )
        .values_list('id_buku_id', flat=True)
    )
    for buku in page_obj:
        buku.dipesan = buku.id_buku in reserved_book_ids

    kategori_list = (
        Buku.objects.exclude(kategori__isnull=True)
        .exclude(kategori='')
        .values_list('kategori', flat=True)
        .distinct()
        .order_by('kategori')
    )
    query_params = request.GET.copy()
    query_params.pop('page', None)

    return render(request, 'katalog/cari_buku.html', {
        'page_obj': page_obj,
        'query': query,
        'kategori_list': kategori_list,
        'selected_kategori': kategori,
        'selected_status': status,
        'pagination_query': query_params.urlencode(),
    })


@role_required('anggota')
def detail_buku(request, id_buku):
    try:
        buku = Buku.objects.select_related().get(pk=id_buku)
    except Buku.DoesNotExist:
        return render(request, 'katalog/buku_tidak_ditemukan.html', status=404)
    _log_activity(request, 'Buku', 'Melihat detail buku', buku.judul)
    anggota = Anggota.objects.filter(id_user=request.user).first()
    active_reservations = Reservasi.objects.filter(
        id_buku=buku,
        status__in=('menunggu', 'siap_diambil'),
    )
    my_reservation = None
    my_loan_request = None
    queue_position = None
    if anggota is not None:
        my_reservation = active_reservations.filter(id_anggota=anggota).first()
        my_loan_request = PermintaanPeminjaman.objects.filter(
            id_anggota=anggota,
            id_buku=buku,
            status='menunggu',
        ).first()
        if my_reservation and my_reservation.status == 'menunggu':
            queue_position = active_reservations.filter(
                status='menunggu',
                requested_at__lte=my_reservation.requested_at,
            ).count()
    perkiraan_kembali = (
        Peminjaman.objects
        .filter(id_buku=buku, tanggal_kembali__isnull=True)
        .order_by('tanggal_jatuh_tempo')
        .values_list('tanggal_jatuh_tempo', flat=True)
        .first()
    )

    from ml.serupa import daftar_buku_serupa
    buku_serupa = daftar_buku_serupa(buku.id_buku)
    ulasan = UlasanBuku.objects.filter(id_buku=buku, status='publik').select_related('id_anggota')
    rata_ulasan = ulasan.aggregate(rata=Avg('rating'))['rata'] or 0
    ulasan_saya = ulasan.filter(id_anggota=anggota).first() if anggota else None
    return render(request, 'katalog/detail_buku.html', {
        'buku': buku,
        'reservasi_aktif': my_reservation,
        'permintaan_peminjaman_aktif': my_loan_request,
        'posisi_antrean': queue_position,
        'jumlah_reservasi': active_reservations.count(),
        'perkiraan_kembali': perkiraan_kembali,
        'buku_serupa': buku_serupa,
        'ulasan_buku': ulasan[:20],
        'rata_ulasan': rata_ulasan,
        'jumlah_ulasan': ulasan.count(),
        'ulasan_saya': ulasan_saya,
    })


@role_required('anggota')
@require_POST
def ajukan_peminjaman(request, id_buku):
    anggota = Anggota.objects.filter(id_user=request.user, status_aktif=1).first()
    if anggota is None:
        return render(request, 'katalog/member_data_missing.html', status=404)

    with transaction.atomic():
        buku = Buku.objects.select_for_update().filter(pk=id_buku).first()
        if buku is None:
            return render(request, 'katalog/buku_tidak_ditemukan.html', status=404)
        if buku.jumlah_tersedia <= 0:
            messages.error(request, 'Buku sudah tidak tersedia. Kamu dapat membuat reservasi.')
            return redirect('detail_buku', id_buku=buku.id_buku)

        permintaan_aktif = PermintaanPeminjaman.objects.filter(
            id_anggota=anggota,
            id_buku=buku,
            status='menunggu',
        ).exists()
        if permintaan_aktif:
            messages.info(request, 'Permintaan peminjaman buku ini masih menunggu konfirmasi.')
        else:
            PermintaanPeminjaman.objects.create(
                id_anggota=anggota,
                id_buku=buku,
            )
            _log_activity(request, 'Peminjaman', 'Mengajukan peminjaman', buku.judul)
            messages.success(
                request,
                'Permintaan peminjaman berhasil dikirim. Pustakawan akan mengonfirmasi saat buku diserahkan.',
            )
    return redirect('pinjaman_saya')


@role_required('anggota')
@require_POST
def reservasi_buku(request, id_buku):
    anggota = Anggota.objects.filter(id_user=request.user).first()
    if anggota is None:
        return render(request, 'katalog/member_data_missing.html', status=404)

    with transaction.atomic():
        buku = Buku.objects.select_for_update().filter(pk=id_buku).first()
        if buku is None:
            return render(request, 'katalog/buku_tidak_ditemukan.html', status=404)
        if Peminjaman.objects.filter(
            id_anggota=anggota,
            id_buku=buku,
            tanggal_kembali__isnull=True,
        ).exists():
            messages.error(request, 'Kamu sedang meminjam buku ini dan tidak dapat membuat reservasi.')
            return redirect('detail_buku', id_buku=buku.id_buku)
        if buku.jumlah_tersedia > 0:
            messages.error(request, 'Reservasi hanya dapat dibuat untuk buku yang sedang tidak tersedia.')
            return redirect('detail_buku', id_buku=buku.id_buku)

        reservasi_sebelumnya = Reservasi.objects.filter(
            id_anggota=anggota,
            id_buku=buku,
            status__in=('menunggu', 'siap_diambil'),
        ).first()
        if reservasi_sebelumnya:
            messages.info(request, 'Kamu sudah memiliki reservasi aktif untuk buku ini.')
        else:
            Reservasi.objects.create(id_anggota=anggota, id_buku=buku)
            _log_activity(request, 'Reservasi', 'Membuat reservasi', buku.judul)
            messages.success(request, 'Reservasi berhasil dibuat. Kami akan memberi tahu saat buku siap diambil.')
    return redirect('pinjaman_saya')


@role_required('anggota')
def rekomendasi_buku(request):
    anggota = Anggota.objects.filter(id_user=request.user).first()
    if anggota is None:
        return render(request, 'katalog/member_data_missing.html', status=404)

    from ml.views import get_service
    from ml.penjelasan import minat_utama, tambah_alasan

    service = get_service()
    konfigurasi = KonfigurasiSistem.objects.get_or_create(pk=1)[0]
    hasil = service.rekomendasi(
        anggota.id_anggota,
        n=konfigurasi.jumlah_rekomendasi,
    )
    hasil = tambah_alasan(service, anggota.id_anggota, hasil)
    ids_buku = [int(id_buku) for id_buku in hasil['id_buku'].tolist()]
    buku_by_id = {
        buku.id_buku: buku
        for buku in Buku.objects.filter(id_buku__in=ids_buku)
    }
    ada_riwayat = bool((service.pinjam['id_anggota'] == anggota.id_anggota).any())
    rekomendasi_items = []
    for row in hasil.to_dict(orient='records'):
        buku = buku_by_id.get(int(row['id_buku']))
        if buku is None:
            continue
        kecocokan = None
        if ada_riwayat:
            kecocokan = max(0, int(round(float(row['skor']) * 100)))
        rekomendasi_items.append({
            'buku': buku,
            'alasan_judul': row['alasan_judul'],
            'kecocokan': kecocokan,
        })

    ada_rekomendasi_personal = bool(rekomendasi_items)
    if len(rekomendasi_items) < konfigurasi.jumlah_rekomendasi:
        ids_sudah_direkomendasikan = [item['buku'].id_buku for item in rekomendasi_items]
        buku_pelengkap = (
            Buku.objects
            .exclude(id_buku__in=ids_sudah_direkomendasikan)
            .order_by('-times_borrowed', 'judul', 'id_buku')
        )
        for buku in buku_pelengkap[:konfigurasi.jumlah_rekomendasi - len(rekomendasi_items)]:
            rekomendasi_items.append({
                'buku': buku,
                'alasan_judul': '',
                'kecocokan': None,
            })

    sumber_rekomendasi = (
        'riwayat' if ada_riwayat and ada_rekomendasi_personal
        else 'katalog' if ada_riwayat
        else 'populer'
    )
    minat = minat_utama(service, anggota.id_anggota) if sumber_rekomendasi == 'riwayat' else []
    _log_activity(request, 'Rekomendasi', 'Membuka rekomendasi')

    return render(request, 'katalog/rekomendasi.html', {
        'rekomendasi_items': rekomendasi_items,
        'recommendation_source': sumber_rekomendasi,
        'minat_utama': minat,
    })


@role_required('anggota')
def pinjaman_saya(request):
    anggota = Anggota.objects.filter(id_user=request.user).first()
    if anggota is None:
        return render(request, 'katalog/member_data_missing.html', status=404)

    pinjaman = (
        Peminjaman.objects
        .filter(id_anggota=anggota)
        .select_related('id_buku', 'pembayaran_denda')
        .order_by('-tanggal_pinjam', '-id_peminjaman')
    )
    hari_ini = timezone.localdate()
    denda_belum_lunas = Peminjaman.objects.filter(
        id_anggota=anggota,
        denda__gt=0,
        pembayaran_denda__isnull=True,
    ).exists()
    buku_direservasi = set(
        Reservasi.objects.filter(
            id_buku_id__in=pinjaman.values_list('id_buku_id', flat=True),
            status__in=('menunggu', 'siap_diambil'),
        ).values_list('id_buku_id', flat=True)
    )
    for item in pinjaman:
        item.bisa_diperpanjang = (
            item.tanggal_kembali is None
            and item.tanggal_jatuh_tempo >= hari_ini
            and item.jumlah_perpanjangan < 1
            and not denda_belum_lunas
            and item.id_buku_id not in buku_direservasi
        )
    reservasi = (
        Reservasi.objects
        .filter(id_anggota=anggota)
        .select_related('id_buku')
        .order_by('-requested_at')
    )
    for item in reservasi:
        if item.status == 'menunggu':
            item.posisi_antrean = Reservasi.objects.filter(
                id_buku=item.id_buku,
                status='menunggu',
                requested_at__lte=item.requested_at,
            ).count()
    permintaan_peminjaman = (
        PermintaanPeminjaman.objects
        .filter(id_anggota=anggota)
        .select_related('id_buku')
        .order_by('-requested_at')
    )
    return render(request, 'katalog/pinjaman_saya.html', {
        'pinjaman': pinjaman,
        'reservasi': reservasi,
        'permintaan_peminjaman': permintaan_peminjaman,
        'hari_ini': hari_ini,
    })


@role_required('anggota')
@require_POST
def perpanjang_peminjaman(request, id_peminjaman):
    anggota = Anggota.objects.filter(id_user=request.user).first()
    if anggota is None:
        return render(request, 'katalog/member_data_missing.html', status=404)

    with transaction.atomic():
        pinjaman = (
            Peminjaman.objects
            .select_for_update()
            .filter(pk=id_peminjaman, id_anggota=anggota)
            .first()
        )
        if pinjaman is None:
            messages.error(request, 'Data peminjaman tidak ditemukan.')
            return redirect('pinjaman_saya')
        if pinjaman.tanggal_kembali is not None:
            messages.error(request, 'Peminjaman yang sudah dikembalikan tidak dapat diperpanjang.')
            return redirect('pinjaman_saya')
        if pinjaman.jumlah_perpanjangan >= 1:
            messages.error(request, 'Peminjaman hanya dapat diperpanjang satu kali.')
            return redirect('pinjaman_saya')

        hari_ini = timezone.localdate()
        if pinjaman.tanggal_jatuh_tempo < hari_ini:
            messages.error(request, 'Peminjaman yang telah jatuh tempo tidak dapat diperpanjang.')
            return redirect('pinjaman_saya')
        if Peminjaman.objects.filter(
            id_anggota=anggota,
            denda__gt=0,
            pembayaran_denda__isnull=True,
        ).exists():
            messages.error(request, 'Lunasi denda yang belum dibayar sebelum memperpanjang pinjaman.')
            return redirect('pinjaman_saya')

        buku = Buku.objects.select_for_update().filter(pk=pinjaman.id_buku_id).first()
        if buku is None:
            messages.error(request, 'Data buku tidak ditemukan.')
            return redirect('pinjaman_saya')
        if Reservasi.objects.filter(
            id_buku=buku,
            status__in=('menunggu', 'siap_diambil'),
        ).exists():
            messages.error(request, 'Peminjaman tidak dapat diperpanjang karena buku sedang direservasi.')
            return redirect('pinjaman_saya')

        pinjaman.tanggal_jatuh_tempo += timedelta(days=7)
        pinjaman.jumlah_perpanjangan += 1
        pinjaman.save(update_fields=('tanggal_jatuh_tempo', 'jumlah_perpanjangan'))
        _buat_notifikasi_anggota(
            anggota,
            'peminjaman',
            'Peminjaman berhasil diperpanjang',
            f'Batas pengembalian buku "{buku.judul}" diperpanjang sampai '
            f'{pinjaman.tanggal_jatuh_tempo:%d-%m-%Y}.',
        )
        _log_activity(request, 'Transaksi', 'Memperpanjang peminjaman', buku.judul)

    messages.success(
        request,
        f'Peminjaman berhasil diperpanjang sampai {pinjaman.tanggal_jatuh_tempo:%d-%m-%Y}.',
    )
    return redirect('pinjaman_saya')


@role_required('anggota')
def bukti_peminjaman(request, id_peminjaman):
    anggota = Anggota.objects.filter(id_user=request.user).first()
    if anggota is None:
        return render(request, 'katalog/member_data_missing.html', status=404)

    pinjaman = get_object_or_404(
        Peminjaman.objects.select_related('id_anggota', 'id_buku'),
        pk=id_peminjaman,
        id_anggota=anggota,
    )
    qr_image = qrcode.make(pinjaman.kode_transaksi)
    qr_buffer = BytesIO()
    qr_image.save(qr_buffer, format='PNG')
    return render(request, 'katalog/bukti_transaksi.html', {
        'pinjaman': pinjaman,
        'qr_code': base64.b64encode(qr_buffer.getvalue()).decode('ascii'),
    })


@role_required('anggota')
def notifikasi_anggota(request):
    anggota = Anggota.objects.filter(id_user=request.user).first()
    if anggota is None:
        return render(request, 'katalog/member_data_missing.html', status=404)

    hari_ini = timezone.localdate()
    konfigurasi = KonfigurasiSistem.objects.get_or_create(pk=1)[0]
    batas_pengingat = hari_ini + timedelta(
        days=konfigurasi.pengingat_sebelum_jatuh_tempo_hari,
    )
    pinjaman = (
        Peminjaman.objects
        .filter(id_anggota=anggota, status_transaksi='dipinjam')
        .filter(tanggal_jatuh_tempo__lte=batas_pengingat)
        .select_related('id_buku')
        .order_by('tanggal_jatuh_tempo')
    )
    if not konfigurasi.notifikasi_dalam_aplikasi:
        pinjaman = pinjaman.none()
    reservasi_siap = Reservasi.objects.filter(
        id_anggota=anggota,
        status='siap_diambil',
    ).select_related('id_buku').order_by('pickup_deadline')
    if not konfigurasi.notifikasi_reservasi:
        reservasi_siap = reservasi_siap.none()
    notifikasi = NotifikasiAnggota.objects.filter(
        id_anggota=anggota,
    )[:50]
    return render(request, 'katalog/notifikasi_anggota.html', {
        'pinjaman': pinjaman,
        'reservasi_siap': reservasi_siap,
        'notifikasi': notifikasi,
        'hari_ini': hari_ini,
    })


@role_required(*ROLE_DASHBOARDS.keys())
def profil_anggota(request):
    anggota = Anggota.objects.filter(id_user=request.user).first()

    if request.method == 'POST':
        action = request.POST.get('action')
        if request.user.must_change_password and action != 'change_password':
            messages.error(request, 'Ganti sandi sementara sebelum memperbarui profil.')
            return redirect('profil_anggota')
        if action == 'update_profile' and anggota is not None:
            nama = request.POST.get('nama', '').strip()
            email = request.POST.get('email', '').strip()
            no_hp = request.POST.get('no_hp', '').strip()
            if not nama:
                messages.error(request, 'Nama wajib diisi.')
            else:
                anggota.nama = nama
                anggota.email = email
                anggota.no_hp = no_hp
                anggota.save(update_fields=('nama', 'email', 'no_hp'))
                _log_activity(request, 'Anggota', 'Memperbarui profil anggota', anggota.kode_anggota)
                messages.success(request, 'Profil berhasil diperbarui.')
                return redirect('profil_anggota')
        elif action == 'change_password':
            current_password = request.POST.get('current_password', '')
            new_password = request.POST.get('new_password', '')
            confirm_password = request.POST.get('confirm_password', '')
            if not request.user.check_password(current_password):
                messages.error(request, 'Kata sandi saat ini tidak cocok.')
            elif new_password != confirm_password:
                messages.error(request, 'Konfirmasi kata sandi baru tidak sama.')
            else:
                try:
                    validate_password(new_password, user=request.user)
                except ValidationError as exc:
                    messages.error(request, ' '.join(exc.messages))
                else:
                    request.user.set_password(new_password)
                    request.user.must_change_password = False
                    request.user.save(update_fields=('password', 'must_change_password'))
                    update_session_auth_hash(request, request.user)
                    _log_activity(request, 'Akun', 'Mengubah kata sandi')
                    messages.success(request, 'Kata sandi berhasil diubah.')
                    return redirect('profil_anggota')
        else:
            messages.error(request, 'Permintaan perubahan profil tidak valid.')

    return render(request, 'katalog/profil_anggota.html', {'anggota': anggota})


@role_required('pustakawan', 'administrator')
def kelola_transaksi(request):
    query = request.GET.get('q', '').strip()
    pinjaman = (
        Peminjaman.objects
        .filter(tanggal_kembali__isnull=True)
        .select_related('id_anggota', 'id_buku')
        .order_by('tanggal_jatuh_tempo', 'id_peminjaman')
    )
    if query:
        pinjaman = pinjaman.filter(
            Q(kode_transaksi__icontains=query)
            | Q(id_anggota__nama__icontains=query)
            | Q(id_anggota__kode_anggota__icontains=query)
            | Q(id_buku__judul__icontains=query)
        )

    buku_direservasi = Reservasi.objects.filter(
        status='siap_diambil',
    ).values_list('id_buku_id', flat=True)
    permintaan_peminjaman = (
        PermintaanPeminjaman.objects
        .filter(status='menunggu')
        .select_related('id_anggota', 'id_buku')
        .order_by('requested_at')
    )
    return render(request, 'katalog/kelola_transaksi.html', {
        'pinjaman': pinjaman[:100],
        'denda_belum_lunas': (
            Peminjaman.objects
            .filter(
                tanggal_kembali__isnull=False,
                denda__gt=0,
                pembayaran_denda__isnull=True,
            )
            .select_related('id_anggota', 'id_buku')
            .order_by('tanggal_kembali', 'id_peminjaman')[:100]
        ),
        'permintaan_peminjaman': permintaan_peminjaman[:100],
        'query': query,
        'anggota_aktif': Anggota.objects.filter(status_aktif=1).order_by('nama'),
        'buku_tersedia': Buku.objects.filter(
            Q(jumlah_tersedia__gt=0) | Q(id_buku__in=buku_direservasi),
        ).order_by('judul'),
        'hari_ini': timezone.localdate(),
    })


def _catat_peminjaman(request, anggota, buku, permintaan=None):
    reservasi_siap = (
        Reservasi.objects
        .select_for_update()
        .filter(id_buku=buku, status='siap_diambil')
        .order_by('requested_at')
        .first()
    )
    menggunakan_reservasi = (
        reservasi_siap is not None
        and reservasi_siap.id_anggota_id == anggota.id_anggota
    )
    if (
        reservasi_siap
        and not menggunakan_reservasi
        and buku.jumlah_tersedia <= 0
    ):
        messages.error(request, 'Buku ini sudah disiapkan untuk anggota yang melakukan reservasi.')
        return False
    if buku.jumlah_tersedia <= 0 and not menggunakan_reservasi:
        messages.error(request, 'Buku sedang tidak tersedia untuk dipinjam.')
        return False
    konfigurasi = KonfigurasiSistem.objects.get_or_create(pk=1)[0]
    jumlah_pinjaman_aktif = Peminjaman.objects.filter(
        id_anggota=anggota,
        tanggal_kembali__isnull=True,
    ).count()
    if jumlah_pinjaman_aktif >= konfigurasi.maksimal_buku_per_anggota:
        messages.error(request, 'Anggota sudah mencapai batas jumlah buku pinjaman.')
        return False

    pinjaman = Peminjaman.objects.create(
        kode_transaksi=uuid4().hex[:16].upper(),
        id_anggota=anggota,
        id_buku=buku,
        tanggal_pinjam=timezone.localdate(),
        tanggal_jatuh_tempo=timezone.localdate() + timedelta(
            days=konfigurasi.lama_pinjam_hari,
        ),
        status_transaksi='dipinjam',
    )
    if menggunakan_reservasi:
        reservasi_siap.status = 'selesai'
        reservasi_siap.completed_at = timezone.localdate()
        reservasi_siap.save(update_fields=('status', 'completed_at'))
    else:
        buku.jumlah_tersedia -= 1
    buku.times_borrowed += 1
    update_fields = ['times_borrowed']
    if not menggunakan_reservasi:
        update_fields.append('jumlah_tersedia')
    buku.save(update_fields=update_fields)
    if permintaan is not None:
        permintaan.status = 'disetujui'
        permintaan.processed_at = timezone.now()
        permintaan.save(update_fields=('status', 'processed_at'))
    _buat_notifikasi_anggota(
        anggota,
        'peminjaman',
        'Permintaan peminjaman disetujui' if permintaan else 'Peminjaman dicatat',
        f'Peminjaman buku "{buku.judul}" berhasil dicatat. '
        f'Batas pengembalian: {pinjaman.tanggal_jatuh_tempo:%d-%m-%Y}.',
    )
    _log_activity(request, 'Transaksi', 'Memproses peminjaman', buku.judul)
    return True


@role_required('pustakawan', 'administrator')
@require_POST
def proses_peminjaman(request):
    try:
        id_anggota = int(request.POST.get('id_anggota', ''))
        id_buku = int(request.POST.get('id_buku', ''))
    except (TypeError, ValueError):
        messages.error(request, 'Pilih anggota dan buku yang valid.')
        return redirect('kelola_transaksi')

    with transaction.atomic():
        anggota = Anggota.objects.select_for_update().filter(
            pk=id_anggota,
            status_aktif=1,
        ).first()
        buku = Buku.objects.select_for_update().filter(pk=id_buku).first()
        if anggota is None:
            messages.error(request, 'Anggota tidak ditemukan atau berstatus nonaktif.')
            return redirect('kelola_transaksi')
        if buku is None:
            messages.error(request, 'Buku tidak ditemukan.')
            return redirect('kelola_transaksi')
        if not _catat_peminjaman(request, anggota, buku):
            return redirect('kelola_transaksi')

    messages.success(request, f'Peminjaman "{buku.judul}" berhasil dicatat.')
    return redirect('kelola_transaksi')


@role_required('pustakawan', 'administrator')
@require_POST
def proses_permintaan_peminjaman(request, id_permintaan):
    with transaction.atomic():
        permintaan = (
            PermintaanPeminjaman.objects
            .select_for_update()
            .filter(pk=id_permintaan)
            .first()
        )
        if permintaan is None:
            messages.error(request, 'Permintaan peminjaman tidak ditemukan.')
            return redirect('kelola_transaksi')
        if permintaan.status != 'menunggu':
            messages.error(request, 'Permintaan peminjaman ini sudah diproses.')
            return redirect('kelola_transaksi')

        anggota = Anggota.objects.select_for_update().filter(
            pk=permintaan.id_anggota_id,
            status_aktif=1,
        ).first()
        buku = Buku.objects.select_for_update().filter(pk=permintaan.id_buku_id).first()
        if anggota is None:
            messages.error(request, 'Anggota tidak ditemukan atau berstatus nonaktif.')
            return redirect('kelola_transaksi')
        if buku is None:
            messages.error(request, 'Buku tidak ditemukan.')
            return redirect('kelola_transaksi')
        if not _catat_peminjaman(request, anggota, buku, permintaan):
            return redirect('kelola_transaksi')

    messages.success(request, f'Peminjaman "{buku.judul}" berhasil dicatat.')
    return redirect('kelola_transaksi')


@role_required('pustakawan', 'administrator')
@require_POST
def tolak_permintaan_peminjaman(request, id_permintaan):
    with transaction.atomic():
        permintaan = (
            PermintaanPeminjaman.objects
            .select_for_update()
            .filter(pk=id_permintaan, status='menunggu')
            .first()
        )
        if permintaan is None:
            messages.error(request, 'Permintaan tidak ditemukan atau sudah diproses.')
            return redirect('kelola_transaksi')
        permintaan.status = 'ditolak'
        permintaan.processed_at = timezone.now()
        permintaan.save(update_fields=('status', 'processed_at'))
        _buat_notifikasi_anggota(
            permintaan.id_anggota,
            'peminjaman',
            'Permintaan peminjaman ditolak',
            f'Permintaan peminjaman buku "{permintaan.id_buku.judul}" ditolak oleh petugas.',
        )

    messages.success(request, 'Permintaan peminjaman berhasil ditolak.')
    return redirect('kelola_transaksi')


@role_required('anggota')
@require_POST
def batalkan_permintaan_peminjaman(request, id_permintaan):
    anggota = Anggota.objects.filter(id_user=request.user).first()
    if anggota is None:
        return render(request, 'katalog/member_data_missing.html', status=404)
    with transaction.atomic():
        permintaan = (
            PermintaanPeminjaman.objects
            .select_for_update()
            .filter(
                pk=id_permintaan,
                id_anggota=anggota,
                status='menunggu',
            )
            .first()
        )
        if permintaan is None:
            messages.error(request, 'Permintaan tidak ditemukan atau sudah diproses.')
            return redirect('pinjaman_saya')
        permintaan.status = 'dibatalkan'
        permintaan.processed_at = timezone.now()
        permintaan.save(update_fields=('status', 'processed_at'))

    messages.success(request, 'Permintaan peminjaman berhasil dibatalkan.')
    return redirect('pinjaman_saya')


@role_required('pustakawan', 'administrator')
@require_POST
def proses_pengembalian(request, id_peminjaman):
    with transaction.atomic():
        pinjaman = (
            Peminjaman.objects
            .select_for_update()
            .select_related('id_buku')
            .filter(pk=id_peminjaman)
            .first()
        )
        if pinjaman is None:
            messages.error(request, 'Data peminjaman tidak ditemukan.')
            return redirect('kelola_transaksi')
        if pinjaman.tanggal_kembali is not None:
            messages.error(request, 'Buku ini sudah tercatat dikembalikan.')
            return redirect('kelola_transaksi')

        hari_ini = timezone.localdate()
        hari_terlambat = max((hari_ini - pinjaman.tanggal_jatuh_tempo).days, 0)
        konfigurasi = KonfigurasiSistem.objects.get_or_create(pk=1)[0]
        pinjaman.tanggal_kembali = hari_ini
        pinjaman.status_transaksi = 'dikembalikan'
        pinjaman.denda = Decimal(min(
            hari_terlambat * konfigurasi.denda_per_hari,
            konfigurasi.batas_denda_per_buku,
        ))
        pinjaman.save(update_fields=('tanggal_kembali', 'status_transaksi', 'denda'))

        buku = Buku.objects.select_for_update().get(pk=pinjaman.id_buku_id)
        reservasi_siap = (
            Reservasi.objects
            .select_for_update()
            .filter(id_buku=buku, status='menunggu')
            .order_by('requested_at', 'id_reservasi')
            .first()
        )
        if reservasi_siap:
            reservasi_siap.status = 'siap_diambil'
            reservasi_siap.pickup_deadline = hari_ini + timedelta(
                days=konfigurasi.batas_reservasi_diambil_hari,
            )
            reservasi_siap.save(update_fields=('status', 'pickup_deadline'))
        else:
            buku.jumlah_tersedia = min(buku.jumlah_total, buku.jumlah_tersedia + 1)
        buku.save(update_fields=('jumlah_tersedia',))
        if pinjaman.denda > 0:
            jumlah_denda = f'{pinjaman.denda:,.0f}'.replace(',', '.')
            _buat_notifikasi_anggota(
                pinjaman.id_anggota,
                'denda',
                'Denda keterlambatan dikenakan',
                f'Pengembalian buku "{buku.judul}" tercatat terlambat '
                f'{hari_terlambat} hari. Denda: Rp {jumlah_denda}.',
            )
        else:
            _buat_notifikasi_anggota(
                pinjaman.id_anggota,
                'peminjaman',
                'Buku berhasil dikembalikan',
                f'Pengembalian buku "{buku.judul}" berhasil dicatat tanpa denda.',
            )
        _log_activity(request, 'Transaksi', 'Memproses pengembalian', pinjaman.kode_transaksi)

    if reservasi_siap:
        messages.success(
            request,
            f'Buku siap diambil oleh {reservasi_siap.id_anggota.nama} sebelum '
            f'{reservasi_siap.pickup_deadline:%d %b %Y}.',
        )
    elif hari_terlambat:
        messages.success(
            request,
            f'Pengembalian berhasil dicatat. Denda keterlambatan: Rp {pinjaman.denda:,.0f}.',
        )
    else:
        messages.success(request, 'Pengembalian berhasil dicatat tanpa denda.')
    return redirect('kelola_transaksi')


@role_required('pustakawan', 'administrator')
@require_POST
def proses_pembayaran_denda(request, id_peminjaman):
    with transaction.atomic():
        pinjaman = (
            Peminjaman.objects
            .select_for_update()
            .select_related('id_anggota', 'id_buku')
            .filter(pk=id_peminjaman)
            .first()
        )
        if pinjaman is None:
            messages.error(request, 'Data peminjaman tidak ditemukan.')
            return redirect('kelola_transaksi')
        if pinjaman.tanggal_kembali is None or pinjaman.denda <= 0:
            messages.error(request, 'Tidak ada denda yang dapat dilunasi untuk transaksi ini.')
            return redirect('kelola_transaksi')
        if PembayaranDenda.objects.filter(id_peminjaman=pinjaman).exists():
            messages.error(request, 'Denda untuk transaksi ini sudah dilunasi.')
            return redirect('kelola_transaksi')

        pembayaran = PembayaranDenda.objects.create(
            id_peminjaman=pinjaman,
            nominal=pinjaman.denda,
            id_petugas=request.user.pk,
        )
        nominal = f'{pembayaran.nominal:,.0f}'.replace(',', '.')
        _buat_notifikasi_anggota(
            pinjaman.id_anggota,
            'denda',
            'Denda berhasil dilunasi',
            f'Denda sebesar Rp {nominal} untuk buku "{pinjaman.id_buku.judul}" '
            'telah dicatat lunas.',
        )
        _log_activity(
            request,
            'Transaksi',
            'Mencatat pelunasan denda',
            f'{pinjaman.kode_transaksi}: Rp {nominal}',
        )

    messages.success(request, f'Pelunasan denda Rp {nominal} berhasil dicatat.')
    return redirect('kelola_transaksi')


@role_required('pustakawan', 'administrator')
def kelola_reservasi(request):
    status_filter = request.GET.get('status', '').strip()
    statuses = {'menunggu', 'siap_diambil', 'selesai', 'dibatalkan', 'kedaluwarsa'}
    hari_ini = timezone.localdate()
    reservasi = Reservasi.objects.select_related('id_anggota', 'id_buku')
    if status_filter == 'kedaluwarsa':
        reservasi = reservasi.filter(
            Q(status='kedaluwarsa')
            | Q(status='siap_diambil', pickup_deadline__lt=hari_ini),
        )
    elif status_filter in statuses:
        reservasi = reservasi.filter(status=status_filter)

    page_obj = Paginator(reservasi, 20).get_page(request.GET.get('page'))
    for item in page_obj:
        item.kedaluwarsa = (
            item.status == 'siap_diambil'
            and item.pickup_deadline is not None
            and item.pickup_deadline < hari_ini
        )
        if item.status == 'menunggu':
            item.posisi_antrean = Reservasi.objects.filter(
                id_buku=item.id_buku,
                status='menunggu',
                requested_at__lte=item.requested_at,
            ).count()

    return render(request, 'katalog/kelola_reservasi.html', {
        'page_obj': page_obj,
        'status_filter': status_filter,
        'jumlah_menunggu': Reservasi.objects.filter(status='menunggu').count(),
        'jumlah_siap': Reservasi.objects.filter(status='siap_diambil').count(),
        'jumlah_kedaluwarsa': Reservasi.objects.filter(
            status='siap_diambil',
            pickup_deadline__lt=hari_ini,
        ).count(),
    })


@role_required('anggota', 'pustakawan', 'administrator')
@require_POST
def batalkan_reservasi(request, id_reservasi):
    with transaction.atomic():
        reservasi = (
            Reservasi.objects
            .select_for_update()
            .select_related('id_buku', 'id_anggota')
            .filter(pk=id_reservasi)
            .first()
        )
        if reservasi is None or (
            request.user.role == 'anggota'
            and reservasi.id_anggota.id_user_id != request.user.id_user
        ):
            messages.error(request, 'Reservasi tidak ditemukan.')
            return redirect('kelola_reservasi' if request.user.role != 'anggota' else 'pinjaman_saya')
        if reservasi.status not in {'menunggu', 'siap_diambil'}:
            messages.error(request, 'Reservasi ini tidak lagi aktif.')
            return redirect('kelola_reservasi' if request.user.role != 'anggota' else 'pinjaman_saya')

        buku = Buku.objects.select_for_update().get(pk=reservasi.id_buku_id)
        was_ready = reservasi.status == 'siap_diambil'
        tandai_kedaluwarsa = (
            request.POST.get('aksi') == 'kedaluwarsa'
            and request.user.role != 'anggota'
            and was_ready
            and reservasi.pickup_deadline is not None
            and reservasi.pickup_deadline < timezone.localdate()
        )
        reservasi.status = 'kedaluwarsa' if tandai_kedaluwarsa else 'dibatalkan'
        reservasi.save(update_fields=('status',))
        if request.user.role != 'anggota':
            _buat_notifikasi_anggota(
                reservasi.id_anggota,
                'reservasi',
                'Reservasi kedaluwarsa' if tandai_kedaluwarsa else 'Reservasi dibatalkan',
                (
                    f'Masa pengambilan buku "{buku.judul}" telah berakhir.'
                    if tandai_kedaluwarsa
                    else f'Reservasi buku "{buku.judul}" dibatalkan oleh petugas.'
                ),
            )
        if was_ready:
            konfigurasi = KonfigurasiSistem.objects.get_or_create(pk=1)[0]
            next_reservation = (
                Reservasi.objects
                .select_for_update()
                .filter(id_buku=buku, status='menunggu')
                .order_by('requested_at', 'id_reservasi')
                .first()
            )
            if next_reservation:
                next_reservation.status = 'siap_diambil'
                next_reservation.pickup_deadline = timezone.localdate() + timedelta(
                    days=konfigurasi.batas_reservasi_diambil_hari,
                )
                next_reservation.save(update_fields=('status', 'pickup_deadline'))
            elif not Reservasi.objects.filter(
                id_buku=buku,
                status='siap_diambil',
            ).exists():
                buku.jumlah_tersedia = min(buku.jumlah_total, buku.jumlah_tersedia + 1)
                buku.save(update_fields=('jumlah_tersedia',))

        _log_activity(
            request,
            'Reservasi',
            'Menandai reservasi kedaluwarsa' if tandai_kedaluwarsa else 'Membatalkan reservasi',
            buku.judul,
        )

    messages.success(
        request,
        'Reservasi ditandai kedaluwarsa.' if tandai_kedaluwarsa else 'Reservasi berhasil dibatalkan.',
    )
    return redirect('kelola_reservasi' if request.user.role != 'anggota' else 'pinjaman_saya')


@role_required('administrator')
def kelola_pengguna(request):
    create_form = StaffAccountForm(request.POST or None)
    if request.method == 'POST' and create_form.is_valid():
        pengguna_baru = create_form.save()
        _log_activity(request, 'Akun', 'Membuat akun staf', pengguna_baru.username)
        messages.success(request, f'Akun "{pengguna_baru.username}" berhasil dibuat.')
        return redirect('kelola_pengguna')

    query = request.GET.get('q', '').strip()
    role_filter = request.GET.get('role', '').strip()
    roles = ('anggota', 'pustakawan', 'administrator', 'kepala_perpustakaan')
    pengguna = Users.objects.all().order_by('role', 'username')
    if query:
        pengguna = pengguna.filter(
            Q(username__icontains=query)
            | Q(anggota__nama__icontains=query)
            | Q(anggota__kode_anggota__icontains=query)
        )
    if role_filter in roles:
        pengguna = pengguna.filter(role=role_filter)

    page_obj = Paginator(pengguna, 15).get_page(request.GET.get('page'))
    anggota_by_user_id = {
        anggota.id_user_id: anggota
        for anggota in Anggota.objects.filter(
            id_user_id__in=[user.id_user for user in page_obj],
        )
    }
    for user in page_obj:
        user.member_profile = anggota_by_user_id.get(user.id_user)
        user.account_active = (
            user.role != 'anggota'
            or bool(user.member_profile and user.member_profile.status_aktif == 1)
        )

    return render(request, 'katalog/kelola_pengguna.html', {
        'page_obj': page_obj,
        'query': query,
        'role_filter': role_filter,
        'roles': roles,
        'create_form': create_form,
    })


@role_required('administrator')
@require_POST
def ubah_peran_pengguna(request, id_user):
    user = get_object_or_404(Users, id_user=id_user)
    role = request.POST.get('role', '').strip()
    roles = {'anggota', 'pustakawan', 'administrator', 'kepala_perpustakaan'}
    if role not in roles:
        messages.error(request, 'Peran yang dipilih tidak valid.')
    elif role == 'anggota' and not Anggota.objects.filter(id_user=user).exists():
        messages.error(request, 'Pengguna belum memiliki data anggota.')
    elif user == request.user and role != 'administrator':
        messages.error(request, 'Peran administrator pada akun yang sedang digunakan tidak dapat diubah.')
    else:
        user.role = role
        user.save(update_fields=('role',))
        _log_activity(request, 'Akun', 'Mengubah peran pengguna', user.username)
        messages.success(request, f'Peran pengguna "{user.username}" berhasil diperbarui.')
    return redirect('kelola_pengguna')


@role_required('administrator')
@require_POST
def atur_kata_sandi_pengguna(request, id_user):
    user = get_object_or_404(Users, id_user=id_user)
    if user == request.user:
        messages.error(request, 'Gunakan halaman Profil Saya untuk mengubah kata sandi akun sendiri.')
        return redirect('kelola_pengguna')
    if user.role == 'anggota':
        messages.error(
            request,
            'Untuk akun anggota, kirim tautan reset agar anggota mengatur kata sandi sendiri.',
        )
        return redirect('kelola_pengguna')

    form = AdminSetPasswordForm(request.POST, user=user)
    if not form.is_valid():
        errors = ' '.join(
            error
            for field_errors in form.errors.values()
            for error in field_errors
        )
        messages.error(request, errors)
        return redirect('kelola_pengguna')

    user.set_password(form.cleaned_data['password1'])
    user.save(update_fields=('password',))
    _log_activity(request, 'Akun', 'Mengatur kata sandi pengguna', user.username)
    messages.success(request, f'Kata sandi pengguna "{user.username}" berhasil diperbarui.')
    return redirect('kelola_pengguna')


@role_required('administrator')
@require_POST
def kirim_tautan_reset_pengguna(request, id_user):
    user = get_object_or_404(Users, id_user=id_user, role='anggota')
    member = _member_for_password_reset(user)
    if not member:
        messages.error(
            request,
            'Anggota harus memiliki akun aktif dan email terdaftar sebelum tautan reset dapat dikirim.',
        )
        return redirect('kelola_pengguna')
    reset_request = PasswordResetRequest.objects.create(
        identifier=member.email.strip(),
    )
    if not _send_password_reset_email(request, user, member):
        messages.error(request, 'Tautan reset gagal dikirim. Periksa konfigurasi email lalu coba lagi.')
        return redirect('kelola_pengguna')

    reset_request.status = 'processed'
    reset_request.save(update_fields=('status',))
    _log_activity(request, 'Akun', 'Mengirim tautan reset kata sandi', user.username)
    messages.success(request, _email_delivery_notice(member.email))
    return redirect('kelola_pengguna')


@role_required('administrator')
@require_POST
def kirim_sandi_sementara_anggota(request, id_user):
    user = get_object_or_404(Users, id_user=id_user, role='anggota')
    member = _member_for_password_reset(user)
    if not member:
        messages.error(
            request,
            'Anggota harus memiliki akun aktif dan email terdaftar sebelum sandi sementara dapat dikirim.',
        )
        return redirect('kelola_pengguna')

    temporary_password = get_random_string(32)
    with transaction.atomic():
        user.set_password(temporary_password)
        user.must_change_password = True
        user.save(update_fields=('password', 'must_change_password'))
        email_sent = _send_temporary_password_email(
            request,
            user,
            member,
            temporary_password,
        )
        if not email_sent:
            transaction.set_rollback(True)

    if not email_sent:
        messages.error(
            request,
            'Sandi anggota tidak diubah karena email sandi sementara gagal dikirim.',
        )
        return redirect('kelola_pengguna')

    _log_activity(request, 'Akun', 'Mengirim sandi sementara anggota', user.username)
    messages.success(
        request,
        f'Sandi sementara dibuat. {_email_delivery_notice(member.email)} '
        'Anggota wajib menggantinya saat masuk.',
    )
    return redirect('kelola_pengguna')


@role_required('administrator')
def permintaan_reset(request):
    query = request.GET.get('q', '').strip()
    status = request.GET.get('status', '').strip()
    permintaan = PasswordResetRequest.objects.all()
    if query:
        permintaan = permintaan.filter(identifier__icontains=query)
    if status in {'pending', 'processed'}:
        permintaan = permintaan.filter(status=status)
    return render(request, 'katalog/permintaan_reset.html', {
        'page_obj': Paginator(permintaan, 15).get_page(request.GET.get('page')),
        'query': query,
        'status_filter': status,
    })


@role_required('administrator')
@require_POST
def tandai_reset_diproses(request, id_request):
    reset_request = get_object_or_404(PasswordResetRequest, pk=id_request)
    if reset_request.status != 'pending':
        messages.info(request, 'Permintaan reset ini sudah diproses sebelumnya.')
        return redirect('permintaan_reset')

    user, member = _password_reset_target(reset_request.identifier)
    if not user or not member:
        messages.error(
            request,
            'Akun aktif dengan email terdaftar tidak ditemukan. Verifikasi identitas, '
            'lalu gunakan reset sandi manual jika akun sudah terhubung.',
        )
        return redirect('permintaan_reset')
    if not _send_password_reset_email(request, user, member):
        messages.error(
            request,
            'Tautan reset gagal dikirim. Permintaan tetap menunggu; periksa konfigurasi email '
            'atau gunakan reset sandi manual setelah identitas diverifikasi.',
        )
        return redirect('permintaan_reset')

    _mark_reset_requests_processed(reset_request.identifier)
    _log_activity(request, 'Akun', 'Memproses permintaan reset', reset_request.identifier)
    messages.success(
        request,
        f'{_email_delivery_notice(member.email)} '
        'Permintaan ditandai sudah diproses.',
    )
    return redirect('permintaan_reset')


@role_required('administrator')
@require_POST
def reset_password_request_manual(request, id_request):
    reset_request = get_object_or_404(PasswordResetRequest, pk=id_request)
    if reset_request.status != 'pending':
        messages.info(request, 'Permintaan reset ini sudah diproses sebelumnya.')
        return redirect('permintaan_reset')

    member = _password_reset_member_for_admin(reset_request.identifier)
    if not member:
        messages.error(
            request,
            'Data anggota aktif tidak ditemukan atau identitasnya tidak unik. Periksa kode '
            'anggota dan verifikasi identitas sebelum mengatur sandi.',
        )
        return redirect('permintaan_reset')
    user = member.id_user
    if user is None:
        username = member.kode_anggota.strip()
        if not username or Users.objects.filter(username__iexact=username).exists():
            messages.error(
                request,
                'Akun dengan kode anggota ini sudah digunakan atau kodenya kosong. '
                'Periksa akun pengguna sebelum melanjutkan.',
            )
            return redirect('permintaan_reset')
        user = Users(username=username, role='anggota')
    elif user.role != 'anggota':
        messages.error(request, 'Data anggota terhubung ke akun dengan peran yang tidak sesuai.')
        return redirect('permintaan_reset')
    if user == request.user:
        messages.error(request, 'Gunakan halaman Profil Saya untuk mengubah kata sandi akun sendiri.')
        return redirect('permintaan_reset')

    form = AdminSetPasswordForm(request.POST, user=user)
    if not form.is_valid():
        errors = ' '.join(
            error
            for field_errors in form.errors.values()
            for error in field_errors
        )
        messages.error(request, errors)
        return redirect('permintaan_reset')

    with transaction.atomic():
        if member.id_user is None:
            user = Users.objects.create_user(
                username=member.kode_anggota.strip(),
                password=form.cleaned_data['password1'],
                role='anggota',
                must_change_password=True,
            )
            member.id_user = user
            member.save(update_fields=('id_user',))
        else:
            user.set_password(form.cleaned_data['password1'])
            user.must_change_password = True
            user.save(update_fields=('password', 'must_change_password'))
        _mark_reset_requests_processed(reset_request.identifier)
        _log_activity(request, 'Akun', 'Mengatur ulang kata sandi dari permintaan', user.username)
    messages.success(
        request,
        f'Akun anggota "{member.kode_anggota}" siap digunakan. Sampaikan username dan sandi '
        'sementara melalui kanal yang aman, lalu minta anggota mengganti sandi setelah masuk.',
    )
    return redirect('permintaan_reset')


@role_required('administrator')
def konfigurasi_sistem(request):
    konfigurasi, _ = KonfigurasiSistem.objects.get_or_create(pk=1)
    if request.method == 'POST':
        batas = {
            'lama_pinjam_hari': (1, 365),
            'maksimal_buku_per_anggota': (1, 30),
            'batas_reservasi_diambil_hari': (1, 30),
            'denda_per_hari': (0, 1000000),
            'batas_denda_per_buku': (0, 10000000),
            'pengingat_sebelum_jatuh_tempo_hari': (0, 30),
            'jumlah_rekomendasi': (1, 20),
            'minimal_riwayat_pinjaman': (0, 100),
        }
        nama_field = {
            'lama_pinjam_hari': 'Lama pinjam',
            'maksimal_buku_per_anggota': 'Maksimal buku per anggota',
            'batas_reservasi_diambil_hari': 'Batas reservasi diambil',
            'denda_per_hari': 'Denda per hari',
            'batas_denda_per_buku': 'Batas denda per buku',
            'pengingat_sebelum_jatuh_tempo_hari': 'Pengingat jatuh tempo',
            'jumlah_rekomendasi': 'Jumlah rekomendasi',
            'minimal_riwayat_pinjaman': 'Minimal riwayat pinjaman',
        }
        nilai_baru = {}
        try:
            for field, (minimum, maximum) in batas.items():
                try:
                    value = int(request.POST.get(field, ''))
                except ValueError:
                    raise ValueError(f'{nama_field[field]} harus berupa bilangan bulat.')
                if not minimum <= value <= maximum:
                    raise ValueError(f'{nama_field[field]} harus antara {minimum} dan {maximum}.')
                nilai_baru[field] = value
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            for field, value in nilai_baru.items():
                setattr(konfigurasi, field, value)
            konfigurasi.email_pengingat = request.POST.get('email_pengingat') == 'on'
            konfigurasi.notifikasi_dalam_aplikasi = request.POST.get('notifikasi_dalam_aplikasi') == 'on'
            konfigurasi.notifikasi_reservasi = request.POST.get('notifikasi_reservasi') == 'on'
            konfigurasi.populer_jika_riwayat_kurang = request.POST.get('populer_jika_riwayat_kurang') == 'on'
            konfigurasi.updated_by = request.user.username
            konfigurasi.save()
            _log_activity(request, 'Konfigurasi', 'Mengubah pengaturan sistem')
            messages.success(request, 'Konfigurasi sistem berhasil disimpan.')
            return redirect('konfigurasi_sistem')

    return render(request, 'katalog/konfigurasi_sistem.html', {'konfigurasi': konfigurasi})


def _filtered_activity_logs(request):
    logs = LogAktivitas.objects.all()
    query = request.GET.get('q', '').strip()
    category = request.GET.get('kategori', '').strip()
    if query:
        logs = logs.filter(
            Q(username__icontains=query)
            | Q(tindakan__icontains=query)
            | Q(detail__icontains=query)
        )
    if category:
        logs = logs.filter(kategori=category)
    return logs, query, category


@role_required('administrator')
def log_aktivitas(request):
    logs, query, category = _filtered_activity_logs(request)
    return render(request, 'katalog/log_aktivitas.html', {
        'page_obj': Paginator(logs, 8).get_page(request.GET.get('page')),
        'query': query,
        'kategori_filter': category,
        'kategori_list': LogAktivitas.objects.values_list('kategori', flat=True).distinct().order_by('kategori'),
    })


@role_required('administrator')
def ekspor_log_aktivitas(request):
    logs, _, _ = _filtered_activity_logs(request)
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="log-aktivitas-sipustaka.csv"'
    writer = csv.writer(response)
    writer.writerow(['Waktu', 'Pengguna', 'Peran', 'Kategori', 'Tindakan', 'Detail', 'IP'])
    for item in logs.iterator():
        writer.writerow([
            item.created_at.isoformat(),
            item.username,
            item.role,
            item.kategori,
            item.tindakan,
            item.detail,
            item.ip_address,
        ])
    return response


# ==========================================================
# FR002 — KELOLA DATA BUKU (+ IMPOR CSV)
# ==========================================================

@role_required('pustakawan', 'administrator')
def kelola_buku(request):
    query = request.GET.get('q', '')
    kategori_filter = request.GET.get('kategori', '')

    buku_list = Buku.objects.all().order_by('-id_buku')

    if query:
        buku_list = buku_list.filter(
            Q(judul__icontains=query) |
            Q(penulis__icontains=query) |
            Q(kode_buku__icontains=query) |
            Q(isbn__icontains=query)
        )
    if kategori_filter:
        buku_list = buku_list.filter(kategori=kategori_filter)

    kategori_unik = Buku.objects.values_list('kategori', flat=True).distinct().exclude(kategori__isnull=True)
    paginator = Paginator(buku_list, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'katalog/kelola_buku.html', {
        'page_obj': page_obj,
        'query': query,
        'kategori_filter': kategori_filter,
        'kategori_unik': kategori_unik,
    })

@role_required('pustakawan', 'administrator')
def tambah_buku(request):
    if request.method == 'POST':
        judul = request.POST.get('judul', '').strip()
        if not judul:
            messages.error(request, 'Judul buku wajib diisi.')
            return redirect('kelola_buku')

        try:
            jumlah_total = int(request.POST.get('jumlah_total') or 5)
        except ValueError:
            messages.error(request, 'Jumlah eksemplar harus berupa bilangan bulat.')
            return redirect('kelola_buku')
        if jumlah_total < 0:
            messages.error(request, 'Jumlah eksemplar tidak boleh negatif.')
            return redirect('kelola_buku')

        kode_buku = request.POST.get('kode_buku') or None
        isbn = request.POST.get('isbn') or None
        if kode_buku and Buku.objects.filter(kode_buku=kode_buku).exists():
            messages.error(request, f'Kode buku "{kode_buku}" sudah terdaftar.')
            return redirect('kelola_buku')
        if isbn and Buku.objects.filter(isbn=isbn).exists():
            messages.error(request, f'ISBN "{isbn}" sudah terdaftar.')
            return redirect('kelola_buku')

        Buku.objects.create(
            kode_buku=kode_buku,
            isbn=isbn,
            judul=judul,
            penulis=request.POST.get('penulis', ''),
            kategori=request.POST.get('kategori', ''),
            section=request.POST.get('section', ''),
            lokasi_rak=request.POST.get('lokasi_rak', ''),
            subjects=request.POST.get('subjects', ''),
            deskripsi=request.POST.get('deskripsi', ''),
            thumbnail=request.POST.get('thumbnail', ''),
            year_published=request.POST.get('year_published', ''),
            jumlah_total=jumlah_total,
            jumlah_tersedia=jumlah_total,
        )
        _log_activity(request, 'Buku', 'Menambah buku', judul)
        messages.success(request, f'Buku "{judul}" berhasil ditambahkan ke katalog.')
    return redirect('kelola_buku')

@role_required('pustakawan', 'administrator')
def edit_buku(request, id_buku):
    buku = get_object_or_404(Buku, id_buku=id_buku)
    if request.method == 'POST':
        kode_buku = request.POST.get('kode_buku') or None
        isbn = request.POST.get('isbn') or None
        if kode_buku and Buku.objects.filter(kode_buku=kode_buku).exclude(pk=buku.pk).exists():
            messages.error(request, f'Kode buku "{kode_buku}" sudah terdaftar.')
            return redirect('kelola_buku')
        if isbn and Buku.objects.filter(isbn=isbn).exclude(pk=buku.pk).exists():
            messages.error(request, f'ISBN "{isbn}" sudah terdaftar.')
            return redirect('kelola_buku')

        buku.kode_buku = kode_buku
        buku.isbn = isbn
        buku.judul = request.POST.get('judul', buku.judul)
        buku.penulis = request.POST.get('penulis', '')
        buku.kategori = request.POST.get('kategori', '')
        buku.section = request.POST.get('section', '')
        buku.lokasi_rak = request.POST.get('lokasi_rak', '')
        buku.subjects = request.POST.get('subjects', '')
        buku.deskripsi = request.POST.get('deskripsi', '')
        buku.thumbnail = request.POST.get('thumbnail', '')
        buku.year_published = request.POST.get('year_published', '')

        try:
            total_baru = int(request.POST.get('jumlah_total') or buku.jumlah_total)
        except ValueError:
            messages.error(request, 'Jumlah eksemplar harus berupa bilangan bulat.')
            return redirect('kelola_buku')
        if total_baru < 0:
            messages.error(request, 'Jumlah eksemplar tidak boleh negatif.')
            return redirect('kelola_buku')
        jumlah_dipinjam = buku.jumlah_total - buku.jumlah_tersedia
        if total_baru < jumlah_dipinjam:
            messages.error(request, 'Jumlah eksemplar tidak boleh kurang dari buku yang sedang dipinjam.')
            return redirect('kelola_buku')

        selisih = total_baru - buku.jumlah_total
        buku.jumlah_total = total_baru
        buku.jumlah_tersedia = max(0, buku.jumlah_tersedia + selisih)
        buku.save()

        _log_activity(request, 'Buku', 'Mengubah data buku', buku.judul)
        messages.success(request, f'Data buku "{buku.judul}" berhasil diperbarui.')
    return redirect('kelola_buku')

@role_required('pustakawan', 'administrator')
def hapus_buku(request, id_buku):
    buku = get_object_or_404(Buku, id_buku=id_buku)
    if request.method == 'POST':
        if buku.jumlah_tersedia < buku.jumlah_total:
            messages.error(request, f'Buku "{buku.judul}" tidak dapat dihapus karena masih ada eksemplar yang sedang dipinjam.')
            return redirect('kelola_buku')
        judul = buku.judul
        buku.delete()
        _log_activity(request, 'Buku', 'Menghapus buku', judul)
        messages.success(request, f'Buku "{judul}" berhasil dihapus.')
    return redirect('kelola_buku')

@role_required('pustakawan', 'administrator')
def impor_buku_csv(request):
    if request.method == 'POST' and request.FILES.get('file_csv'):
        file_csv = request.FILES['file_csv']
        if not file_csv.name.endswith('.csv'):
            messages.error(request, 'Format berkas tidak valid. Harap unggah file .csv.')
            return redirect('kelola_buku')

        try:
            df = pd.read_csv(file_csv)
            kolom_wajib = {'judul', 'penulis', 'kategori', 'section', 'subjects'}
            if not kolom_wajib.issubset(set(df.columns)):
                messages.error(request, f'Struktur kolom CSV tidak sesuai. Kolom wajib: {", ".join(kolom_wajib)}')
                return redirect('kelola_buku')

            df = df.fillna({'penulis': '', 'kategori': 'Umum', 'section': '', 'subjects': '', 'times_borrowed': 0, 'year_published': ''})

            objek_buku = []
            for _, row in df.iterrows():
                if not str(row['judul']).strip():
                    continue
                objek_buku.append(Buku(
                    judul=str(row['judul']).strip(),
                    penulis=str(row['penulis']).strip(),
                    kategori=str(row['kategori']).strip(),
                    section=str(row['section']).strip(),
                    subjects=str(row['subjects']).strip(),
                    times_borrowed=int(float(row['times_borrowed'])) if pd.notna(row['times_borrowed']) else 0,
                    rating_angka=float(row['rating_angka']) if 'rating_angka' in df.columns and pd.notna(row['rating_angka']) else None,
                    year_published=str(row['year_published']).replace('.0', '').strip(),
                    jumlah_total=5,
                    jumlah_tersedia=5
                ))

            Buku.objects.bulk_create(objek_buku, batch_size=500)
            _log_activity(request, 'Buku', 'Mengimpor data buku', str(len(objek_buku)))
            messages.success(request, f'Berhasil mengimpor {len(objek_buku)} data buku dari CSV!')
        except Exception as e:
            messages.error(request, f'Terjadi kesalahan saat memproses CSV: {str(e)}')

    return redirect('kelola_buku')


# ==========================================================
# FR004 — KELOLA DATA ANGGOTA
# ==========================================================

@role_required('pustakawan', 'administrator')
def kelola_anggota(request):
    query = request.GET.get('q', '')
    jenis_filter = request.GET.get('jenis', '')

    anggota_list = Anggota.objects.select_related('id_user').all().order_by('-id_anggota')

    if query:
        anggota_list = anggota_list.filter(
            Q(nama__icontains=query) |
            Q(kode_anggota__icontains=query) |
            Q(prodi_unit__icontains=query)
        )
    if jenis_filter:
        anggota_list = anggota_list.filter(jenis_anggota=jenis_filter)

    paginator = Paginator(anggota_list, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(request, 'katalog/kelola_anggota.html', {
        'page_obj': page_obj,
        'query': query,
        'jenis_filter': jenis_filter,
    })

@role_required('pustakawan', 'administrator')
def tambah_anggota(request):
    if request.method == 'POST':
        kode_anggota = request.POST.get('kode_anggota', '').strip()
        nama = request.POST.get('nama', '').strip()
        password = request.POST.get('password', '')

        if not kode_anggota or not nama:
            messages.error(request, 'NIM/NIP dan nama wajib diisi.')
            return redirect('kelola_anggota')
        try:
            validate_password(password)
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
            return redirect('kelola_anggota')
        if (
            Anggota.objects.filter(kode_anggota=kode_anggota).exists()
            or Users.objects.filter(username=kode_anggota).exists()
        ):
            messages.error(request, f'NIM/NIP "{kode_anggota}" sudah terdaftar.')
            return redirect('kelola_anggota')

        with transaction.atomic():
            user_baru = Users.objects.create_user(
                username=kode_anggota,
                password=password,
                role='anggota',
            )
            Anggota.objects.create(
                id_user=user_baru,
                kode_anggota=kode_anggota,
                nama=nama,
                jenis_anggota=request.POST.get('jenis_anggota', 'Mahasiswa'),
                prodi_unit=request.POST.get('prodi_unit', ''),
                jenis_kelamin=request.POST.get('jenis_kelamin', ''),
                email=request.POST.get('email', ''),
                no_hp=request.POST.get('no_hp', ''),
                status_aktif=1
            )
        _log_activity(request, 'Anggota', 'Mendaftarkan anggota', kode_anggota)
        messages.success(request, f'Anggota "{nama}" berhasil didaftarkan.')
    return redirect('kelola_anggota')

@role_required('pustakawan', 'administrator')
def edit_anggota(request, id_anggota):
    anggota = get_object_or_404(Anggota, id_anggota=id_anggota)
    if request.method == 'POST':
        anggota.nama = request.POST.get('nama', anggota.nama)
        anggota.jenis_anggota = request.POST.get('jenis_anggota', anggota.jenis_anggota)
        anggota.prodi_unit = request.POST.get('prodi_unit', '')
        anggota.jenis_kelamin = request.POST.get('jenis_kelamin', '')
        anggota.email = request.POST.get('email', '')
        anggota.no_hp = request.POST.get('no_hp', '')
        anggota.save()
        _log_activity(request, 'Anggota', 'Mengubah data anggota', anggota.kode_anggota)
        messages.success(request, f'Data anggota "{anggota.nama}" berhasil diperbarui.')
    return redirect('kelola_anggota')

@role_required('pustakawan', 'administrator')
def toggle_status_anggota(request, id_anggota):
    anggota = get_object_or_404(Anggota, id_anggota=id_anggota)
    if request.method == 'POST':
        anggota.status_aktif = 0 if anggota.status_aktif == 1 else 1
        anggota.save()
        _log_activity(
            request,
            'Anggota',
            'Mengaktifkan anggota' if anggota.status_aktif == 1 else 'Menonaktifkan anggota',
            anggota.kode_anggota,
        )
        status_teks = 'diaktifkan' if anggota.status_aktif == 1 else 'dinonaktifkan'
        messages.success(request, f'Status keanggotaan "{anggota.nama}" berhasil {status_teks}.')
    return redirect('kelola_anggota')


@role_required('pustakawan')
def laporan_operasional(request):
    hari_ini = timezone.localdate()
    periode = request.GET.get('periode', '7_hari')
    if periode == 'hari_ini':
        tanggal_mulai = hari_ini
    elif periode == 'bulan_ini':
        tanggal_mulai = hari_ini.replace(day=1)
    else:
        periode = '7_hari'
        tanggal_mulai = hari_ini - timedelta(days=6)

    konfigurasi = KonfigurasiSistem.objects.get_or_create(pk=1)[0]
    pinjaman_periode = Peminjaman.objects.filter(
        tanggal_pinjam__gte=tanggal_mulai,
        tanggal_pinjam__lte=hari_ini,
    )
    pengembalian_periode = Peminjaman.objects.filter(
        tanggal_kembali__gte=tanggal_mulai,
        tanggal_kembali__lte=hari_ini,
    )
    terlambat = (
        Peminjaman.objects
        .filter(tanggal_kembali__isnull=True, tanggal_jatuh_tempo__lt=hari_ini)
        .select_related('id_anggota', 'id_buku')
        .order_by('tanggal_jatuh_tempo')
    )
    for item in terlambat:
        hari_terlambat = (hari_ini - item.tanggal_jatuh_tempo).days
        item.hari_terlambat = hari_terlambat
        item.perkiraan_denda = min(
            hari_terlambat * konfigurasi.denda_per_hari,
            konfigurasi.batas_denda_per_buku,
        )

    transaksi_terbaru = (
        Peminjaman.objects
        .filter(
            Q(tanggal_pinjam__gte=tanggal_mulai)
            | Q(tanggal_kembali__gte=tanggal_mulai),
        )
        .select_related('id_anggota', 'id_buku')
        .order_by('-id_peminjaman')[:15]
    )
    denda_tercatat = pengembalian_periode.aggregate(total=Sum('denda'))['total'] or 0
    return render(request, 'katalog/laporan_operasional.html', {
        'periode': periode,
        'jumlah_peminjaman': pinjaman_periode.count(),
        'jumlah_pengembalian': pengembalian_periode.count(),
        'jumlah_terlambat': terlambat.count(),
        'denda_tercatat': denda_tercatat,
        'terlambat': terlambat[:10],
        'transaksi_terbaru': transaksi_terbaru,
        'hari_ini': hari_ini,
    })


# ==========================================================
# FR010 — LAPORAN DAN STATISTIK
# ==========================================================

@role_required('administrator', 'kepala_perpustakaan')
def dashboard_laporan(request):
    # Ringkasan KPI Utama
    total_judul_buku = Buku.objects.count()
    total_eksemplar = Buku.objects.aggregate(total=Sum('jumlah_total'))['total'] or 0
    total_anggota_aktif = Anggota.objects.filter(status_aktif=1).count()
    total_dipinjam = Peminjaman.objects.filter(status_transaksi='dipinjam').count()
    total_terlambat = Peminjaman.objects.filter(status_transaksi='terlambat').count()
    total_denda = Peminjaman.objects.aggregate(total=Sum('denda'))['total'] or 0

    # Data Grafik 1: Distribusi Koleksi per Kategori (Top 7)
    kategori_stats = (
        Buku.objects.values('kategori')
        .annotate(jumlah=Count('id_buku'))
        .order_by('-jumlah')[:7]
    )
    label_kategori = [item['kategori'] or 'Lainnya' for item in kategori_stats]
    data_kategori = [item['jumlah'] for item in kategori_stats]

    # Data Grafik 2: Top 5 Buku Paling Sering Dipinjam (berdasarkan times_borrowed)
    buku_populer = Buku.objects.order_by('-times_borrowed')[:5]
    label_populer = [b.judul[:28] + ('...' if len(b.judul) > 28 else '') for b in buku_populer]
    data_populer = [b.times_borrowed for b in buku_populer]

    # Daftar Riwayat Transaksi Terbaru untuk Tabel Laporan
    transaksi_terbaru = Peminjaman.objects.select_related('id_anggota', 'id_buku').order_by('-id_peminjaman')[:15]
    aktivitas_pencarian = LogAktivitas.objects.filter(
        kategori='Buku',
        tindakan='Mencari buku',
    ).count()
    aktivitas_detail = LogAktivitas.objects.filter(
        kategori='Buku',
        tindakan='Melihat detail buku',
    ).count()
    aktivitas_rekomendasi = LogAktivitas.objects.filter(
        kategori='Rekomendasi',
        tindakan='Membuka rekomendasi',
    ).count()
    total_reservasi = Reservasi.objects.count()

    return render(request, 'katalog/dashboard_laporan.html', {
        'total_judul_buku': total_judul_buku,
        'total_eksemplar': total_eksemplar,
        'total_anggota_aktif': total_anggota_aktif,
        'total_dipinjam': total_dipinjam,
        'total_terlambat': total_terlambat,
        'total_denda': total_denda,
        'label_kategori_json': json.dumps(label_kategori),
        'data_kategori_json': json.dumps(data_kategori),
        'label_populer_json': json.dumps(label_populer),
        'data_populer_json': json.dumps(data_populer),
        'buku_populer': buku_populer,
        'transaksi_terbaru': transaksi_terbaru,
        'aktivitas_pencarian': aktivitas_pencarian,
        'aktivitas_detail': aktivitas_detail,
        'aktivitas_rekomendasi': aktivitas_rekomendasi,
        'total_reservasi': total_reservasi,
    })

@role_required('administrator', 'kepala_perpustakaan')
def ekspor_laporan_csv(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="laporan_statistik_sipustaka.csv"'

    writer = csv.writer(response)
    writer.writerow(['ID Buku', 'Judul Buku', 'Penulis', 'Kategori', 'Section', 'Tahun Terbit', 'Total Dipinjam', 'Stok Tersedia', 'Stok Total'])

    for buku in Buku.objects.all().order_by('-times_borrowed'):
        writer.writerow([
            buku.id_buku,
            buku.judul,
            buku.penulis,
            buku.kategori,
            buku.section,
            buku.year_published,
            buku.times_borrowed,
            buku.jumlah_tersedia,
            buku.jumlah_total,
        ])

    return response


def feedback_umum(request):
    anggota = None
    if request.user.is_authenticated:
        anggota = Anggota.objects.filter(id_user=request.user).first()

    if request.method == 'POST':
        rating = request.POST.get('rating', '').strip()
        rating = int(rating) if rating.isdigit() and 1 <= int(rating) <= 5 else None
        kategori = request.POST.get('kategori', 'umum')
        pesan = request.POST.get('pesan', '').strip()
        if len(pesan) < 5:
            messages.error(request, 'Pesan feedback minimal 5 karakter.')
        else:
            tiket = f'TKT-{timezone.now():%Y%m%d}-{uuid4().hex[:6].upper()}'
            feedback = Feedback.objects.create(
                kode_tiket=tiket,
                id_anggota=anggota,
                nama='' if anggota else request.POST.get('nama', '').strip(),
                email='' if anggota else request.POST.get('email', '').strip(),
                kategori=kategori if kategori in dict(Feedback.KATEGORI_CHOICES) else 'umum',
                pesan=pesan,
                rating=rating,
                lampiran=request.FILES.get('lampiran'),
                anonim=request.POST.get('anonim') == 'on',
            )
            if anggota:
                _buat_notifikasi_anggota(
                    anggota, 'peminjaman', 'Feedback telah diterima',
                    f'Tiket {tiket} berhasil dibuat dan akan ditinjau oleh petugas.',
                )
            _log_activity(request, 'Feedback', 'Mengirim feedback', f'{tiket}: {kategori}')
            messages.success(request, f'Feedback berhasil dikirim. Nomor tiket: {tiket}')
            return redirect('feedback_umum')

    riwayat = Feedback.objects.filter(id_anggota=anggota).order_by('-created_at') if anggota else Feedback.objects.none()
    return render(request, 'katalog/feedback_umum.html', {'anggota': anggota, 'riwayat': riwayat})


@require_POST
def quick_feedback(request):
    nilai = request.POST.get('nilai', '').strip()
    pertanyaan = request.POST.get('pertanyaan', 'Kepuasan layanan')
    if nilai not in {'baik', 'cukup', 'tidak_puas'}:
        messages.error(request, 'Pilihan feedback tidak valid.')
        return redirect(request.META.get('HTTP_REFERER') or 'dashboard')

    rating = {'baik': 5, 'cukup': 3, 'tidak_puas': 1}[nilai]
    anggota = Anggota.objects.filter(id_user=request.user).first() if request.user.is_authenticated else None
    Feedback.objects.create(
        kode_tiket=f'QK-{timezone.now():%Y%m%d}-{uuid4().hex[:6].upper()}',
        id_anggota=anggota,
        kategori='umum',
        pesan=f'Quick feedback: {pertanyaan}',
        rating=rating,
        anonim=request.POST.get('anonim') == 'on',
    )
    messages.success(request, 'Terima kasih atas feedback singkatmu.')
    return redirect(request.META.get('HTTP_REFERER') or 'dashboard')


@role_required('anggota')
@require_POST
def tambah_ulasan_buku(request, id_buku):
    buku = get_object_or_404(Buku, pk=id_buku)
    anggota = get_object_or_404(Anggota, id_user=request.user)
    try:
        rating = int(request.POST.get('rating', '0'))
    except (TypeError, ValueError):
        rating = 0
    komentar = request.POST.get('komentar', '').strip()
    if rating not in range(1, 6) or len(komentar) < 3:
        messages.error(request, 'Rating dan komentar ulasan wajib diisi.')
        return redirect('detail_buku', id_buku=id_buku)

    pernah_meminjam = Peminjaman.objects.filter(id_anggota=anggota, id_buku=buku).exists()
    UlasanBuku.objects.update_or_create(
        id_anggota=anggota,
        id_buku=buku,
        defaults={
            'rating': rating,
            'komentar': komentar,
            'terverifikasi': pernah_meminjam,
            'status': 'publik',
        },
    )
    _log_activity(request, 'Feedback', 'Menulis ulasan buku', buku.judul)
    messages.success(request, 'Ulasan buku berhasil disimpan.')
    return redirect('detail_buku', id_buku=id_buku)


@role_required('anggota')
@require_POST
def laporkan_ulasan(request, id_ulasan):
    ulasan = get_object_or_404(UlasanBuku, pk=id_ulasan)
    ulasan.jumlah_laporan += 1
    if ulasan.jumlah_laporan >= 3:
        ulasan.status = 'pending'
    ulasan.save(update_fields=['jumlah_laporan', 'status'])
    messages.success(request, 'Laporan ulasan telah diteruskan untuk moderasi.')
    return redirect('detail_buku', id_buku=ulasan.id_buku_id)


@role_required('pustakawan', 'administrator', 'kepala_perpustakaan')
def kelola_feedback(request):
    status = request.GET.get('status', '').strip()
    kategori = request.GET.get('kategori', '').strip()
    prioritas = request.GET.get('prioritas', '').strip()
    search = request.GET.get('q', '').strip()
    feedback_list = Feedback.objects.select_related('id_anggota', 'id_buku').all()
    if status:
        feedback_list = feedback_list.filter(status=status)
    if kategori:
        feedback_list = feedback_list.filter(kategori=kategori)
    if prioritas:
        feedback_list = feedback_list.filter(prioritas=prioritas)
    if search:
        feedback_list = feedback_list.filter(
            Q(kode_tiket__icontains=search) | Q(pesan__icontains=search)
            | Q(nama__icontains=search) | Q(email__icontains=search)
        )

    ulasan = UlasanBuku.objects.select_related('id_anggota', 'id_buku').all()
    ratings = ulasan.aggregate(rata=Avg('rating'), jumlah=Count('id'))
    feedback_ratings = Feedback.objects.exclude(rating__isnull=True).aggregate(rata=Avg('rating'), jumlah=Count('id'))
    statistik_kategori = Feedback.objects.values('kategori').annotate(jumlah=Count('id')).order_by('-jumlah')
    context = {
        'feedback_list': Paginator(feedback_list, 15).get_page(request.GET.get('page')),
        'ulasan': ulasan[:30],
        'rata_ulasan': ratings['rata'] or 0,
        'jumlah_ulasan': ratings['jumlah'] or 0,
        'rata_feedback': feedback_ratings['rata'] or 0,
        'jumlah_feedback_rating': feedback_ratings['jumlah'] or 0,
        'statistik_kategori': statistik_kategori,
        'selected_status': status,
        'selected_kategori': kategori,
        'selected_prioritas': prioritas,
        'search': search,
    }
    return render(request, 'katalog/kelola_feedback.html', context)


@role_required('pustakawan', 'administrator', 'kepala_perpustakaan')
@require_POST
def proses_feedback(request, id_feedback):
    feedback = get_object_or_404(Feedback, pk=id_feedback)
    feedback.status = request.POST.get('status', feedback.status)
    feedback.prioritas = request.POST.get('prioritas', feedback.prioritas)
    feedback.save(update_fields=['status', 'prioritas', 'updated_at'])
    _log_activity(request, 'Feedback', 'Memproses tiket', feedback.kode_tiket)
    messages.success(request, f'Tiket {feedback.kode_tiket} diperbarui.')
    return redirect('kelola_feedback')


@role_required('pustakawan', 'administrator', 'kepala_perpustakaan')
@require_POST
def tanggapi_feedback(request, id_feedback):
    feedback = get_object_or_404(Feedback, pk=id_feedback)
    tanggapan = request.POST.get('tanggapan', '').strip()
    if not tanggapan:
        messages.error(request, 'Tanggapan tidak boleh kosong.')
    else:
        feedback.tanggapan_admin = tanggapan
        feedback.status = 'selesai'
        feedback.save(update_fields=['tanggapan_admin', 'status', 'updated_at'])
        if feedback.id_anggota:
            _buat_notifikasi_anggota(
                feedback.id_anggota, 'peminjaman', f'Tiket {feedback.kode_tiket} ditanggapi',
                tanggapan,
            )
        messages.success(request, 'Tanggapan berhasil dikirim.')
    return redirect('kelola_feedback')


@role_required('pustakawan', 'administrator', 'kepala_perpustakaan')
@require_POST
def moderasi_ulasan(request, id_ulasan):
    ulasan = get_object_or_404(UlasanBuku, pk=id_ulasan)
    ulasan.status = request.POST.get('status', ulasan.status)
    if ulasan.status not in {'pending', 'publik', 'ditolak'}:
        ulasan.status = 'pending'
    ulasan.save(update_fields=['status', 'updated_at'])
    messages.success(request, 'Status ulasan berhasil diperbarui.')
    return redirect('kelola_feedback')


@role_required('pustakawan', 'administrator', 'kepala_perpustakaan')
def ekspor_feedback_csv(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="feedback_sipustaka.csv"'
    writer = csv.writer(response)
    writer.writerow(['Kode Tiket', 'Nama', 'Email', 'Kategori', 'Rating', 'Pesan', 'Status', 'Prioritas', 'Dibuat'])
    for item in Feedback.objects.all().order_by('-created_at'):
        writer.writerow([
            item.kode_tiket,
            item.nama or (item.id_anggota.nama if item.id_anggota else 'Anonim'),
            item.email or (item.id_anggota.email if item.id_anggota else ''),
            item.get_kategori_display(),
            item.rating or '',
            item.pesan,
            item.get_status_display(),
            item.get_prioritas_display(),
            timezone.localtime(item.created_at).strftime('%Y-%m-%d %H:%M'),
        ])
    return response