"""Halaman Rekomendasi Buku (FR009).
Memanggil RecommendationService langsung (tanpa lewat HTTP).
Empat kondisi tampilan: ada, belum_ada_riwayat, tidak_ditemukan, gagal
"""
import logging

from django.shortcuts import render
from ml.penjelasan import minat_utama, tambah_alasan
from ml.views import get_service

from .ketersediaan import status_ketersediaan

logger = logging.getLogger(__name__)
JUMLAH = 5
TEMPLATE = "rekomendasi/halaman.html"

def halaman_rekomendasi(request, id_anggota):
    try:
        svc = get_service()
        ada_riwayat = bool((svc.pinjam["id_anggota"] == id_anggota).any())
        hasil = svc.rekomendasi(id_anggota, n=JUMLAH)
        hasil = tambah_alasan(svc, id_anggota, hasil)
        minat = minat_utama(svc, id_anggota) if ada_riwayat else []
        status = status_ketersediaan(hasil["id_buku"].tolist()) or {}

        kartu = []
        for r in hasil.to_dict(orient="records"):
            id_buku = int(r["id_buku"])
            kategori = r["kategori"] if isinstance(r["kategori"], str) else ""
            kartu.append({
                "id_buku": id_buku,
                "judul": r["judul"],
                "kategori": kategori,
                "kecocokan": max(0, int(round(float(r["skor"]) * 100))) if ada_riwayat else None,
                "alasan": r["alasan_judul"],
                "tersedia": status.get(id_buku),
            })
    except Exception:
        logger.exception("Gagal memuat rekomendasi untuk anggota %s", id_anggota)
        return render(request, TEMPLATE, {"kondisi": "gagal"}, status=503)

    if not kartu:
        kondisi = "tidak_ditemukan"
    elif ada_riwayat:
        kondisi = "ada"
    else:
        kondisi = "belum_ada_riwayat"

    return render(request, TEMPLATE, {
        "kondisi": kondisi, 
        "kartu": kartu,
        "minat": minat,
        "id_anggota": id_anggota,
    })