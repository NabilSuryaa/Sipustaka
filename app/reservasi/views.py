from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import services
from .models import Reservasi


def kelola_reservasi(request):
    status = request.GET.get('status', '').strip()
    query = request.GET.get('q', '').strip()

    daftar = Reservasi.objects.select_related('anggota', 'buku').order_by(
        '-tanggal_reservasi', '-id_reservasi'
    )

    if status in dict(Reservasi.PILIHAN_STATUS):
        daftar = daftar.filter(status=status)
    else:
        status = ''

    if query:
        daftar = daftar.filter(
            Q(buku__judul__icontains=query)
            | Q(anggota__nama__icontains=query)
            | Q(anggota__kode_anggota__icontains=query)
        )

    paginator = Paginator(daftar, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    hitung = dict(
        Reservasi.objects.values_list('status').annotate(n=Count('pk'))
    )
    ringkasan = [
        (kode, label, hitung.get(kode, 0))
        for kode, label in Reservasi.PILIHAN_STATUS
    ]

    return render(request, 'reservasi/kelola_reservasi.html', {
        'page_obj': page_obj,
        'status_filter': status,
        'query': query,
        'ringkasan': ringkasan,
        'pilihan_status': Reservasi.PILIHAN_STATUS,
    })


@require_POST
def aksi_selesaikan(request, id_reservasi):
    reservasi = get_object_or_404(Reservasi, pk=id_reservasi)
    try:
        services.selesaikan_reservasi(reservasi)
        messages.success(request, f'Reservasi #{id_reservasi} ditandai Selesai.')
    except services.ReservasiError as e:
        messages.error(request, str(e))
    return redirect('kelola_reservasi')


@require_POST
def aksi_batalkan(request, id_reservasi):
    reservasi = get_object_or_404(Reservasi, pk=id_reservasi)
    try:
        services.batalkan_reservasi(reservasi)
        messages.success(request, f'Reservasi #{id_reservasi} dibatalkan.')
    except services.ReservasiError as e:
        messages.error(request, str(e))
    return redirect('kelola_reservasi')


@require_POST
def aksi_kedaluwarsa(request):
    jumlah = services.kedaluwarsakan_reservasi()
    messages.success(request, f'{jumlah} reservasi diubah menjadi Kedaluwarsa.')
    return redirect('kelola_reservasi')