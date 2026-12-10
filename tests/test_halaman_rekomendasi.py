"""Black-box test halaman Rekomendasi (FR009): empat kondisi tampilan.

Skenario:
  H1 anggota dengan riwayat      -> kartu + Kecocokan + alasan      (200)
  H2 anggota tanpa riwayat (A1)  -> buku populer tanpa Kecocokan    (200)
  H3 service tidak menghasilkan buku -> "Rekomendasi tidak ditemukan" (200)
  H4 service error               -> "Rekomendasi gagal dimuat"      (503)
"""
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from django.test import Client, override_settings

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))  # agar app "rekomendasi" bisa diimpor

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [str(ROOT / "backend" / "rekomendasi" / "templates")],
    "APP_DIRS": False,
    "OPTIONS": {},
}]


@pytest.fixture(autouse=True)
def pengaturan_halaman():
    with override_settings(ROOT_URLCONF="rekomendasi.urls", TEMPLATES=TEMPLATES):
        yield


class _ServiceKosong:
    """Service palsu: tidak ada riwayat dan tidak ada buku yang cocok."""
    pinjam = pd.DataFrame({"id_anggota": [], "id_buku": []})

    def rekomendasi(self, id_anggota, n=5):
        return pd.DataFrame({"id_buku": [], "judul": [], "kategori": [], "skor": []})


def buka(id_anggota):
    return Client().get(f"/rekomendasi/{id_anggota}/")


def test_h1_anggota_dengan_riwayat():
    r = buka(1)
    teks = r.content.decode("utf-8")
    assert r.status_code == 200
    assert "Berdasarkan minatmu pada" in teks
    assert "Kecocokan" in teks
    assert "Karena kamu meminjam" in teks


def test_h2_anggota_tanpa_riwayat_skenario_a1():
    r = buka(99999)
    teks = r.content.decode("utf-8")
    assert r.status_code == 200
    assert "Riwayat peminjamanmu belum ada" in teks
    assert "Populer di perpustakaan" in teks
    assert "Kecocokan" not in teks


def test_h3_rekomendasi_tidak_ditemukan():
    with patch("rekomendasi.views.get_service", return_value=_ServiceKosong()):
        r = buka(1)
    assert r.status_code == 200
    assert "Rekomendasi tidak ditemukan" in r.content.decode("utf-8")


def test_h4_gagal_dimuat():
    with patch("rekomendasi.views.get_service", side_effect=RuntimeError("uji")):
        r = buka(1)
    teks = r.content.decode("utf-8")
    assert r.status_code == 503
    assert "Rekomendasi gagal dimuat" in teks
    assert "Coba lagi" in teks