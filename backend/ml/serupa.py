"""Buku serupa untuk halaman Detail Buku (FR009).

Membungkus RecommendationService.buku_serupa: hasil dari model digabung dengan
data Buku di database (penulis, ketersediaan). Bila model gagal atau buku tidak
dikenal model, hasilnya daftar kosong sehingga Detail Buku tetap tampil normal.
"""
import logging

logger = logging.getLogger(__name__)

JUMLAH_DEFAULT = 4


def daftar_buku_serupa(id_buku, n=JUMLAH_DEFAULT, service=None):
    """Kembalikan list dict {'buku': <Buku>, 'kemiripan': persen (int)}.

    Buku tanpa kemiripan (skor 0) dan buku yang tidak ada di database dibuang.
    """
    from katalog.models import Buku

    try:
        if service is None:
            from ml.views import get_service
            service = get_service()
        hasil = service.buku_serupa(id_buku, n=n)
    except ValueError:
        return []
    except Exception:
        logger.exception("Gagal memuat buku serupa untuk id_buku %s", id_buku)
        return []

    ids = [int(i) for i in hasil["id_buku"].tolist()]
    peta = {b.id_buku: b for b in Buku.objects.filter(id_buku__in=ids)}

    daftar = []
    for baris in hasil.to_dict(orient="records"):
        buku = peta.get(int(baris["id_buku"]))
        skor = float(baris["skor"])
        if buku is None or skor <= 0:
            continue
        daftar.append({"buku": buku, "kemiripan": int(round(skor * 100))})
    return daftar