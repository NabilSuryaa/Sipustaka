"""Penjelasan hasil rekomendasi (FR009): alasan per buku dan minat utama anggota.

Dipisah dari model.py supaya RecommendationService dan tesnya tidak tersentuh.
"""

import pandas as pd
from sklearn.metrics.pairwise import cosine_similarity

def _dipinjam(svc, id_anggota):
    return svc.pinjam.loc[svc.pinjam["id_anggota"] == id_anggota, "id_buku"].unique()

def minat_utama(svc, id_anggota, k=2):
    """Kategori yang paling sering dipinjam anggota (maksimal k)."""
    dipinjam = _dipinjam(svc, id_anggota)
    kategori = svc.buku.loc[svc.buku["id_buku"].isin(dipinjam), "kategori"].dropna()
    return kategori.value_counts().head(k).index.tolist()

def tambah_alasan(svc, id_anggota, hasil):
    """Tambah kolom 'alasan_judul': buku yang pernah dipinjam anggota dan paling mirip dengan tiap buku rekomendasi.
    Kosong untuk skenario A1."""
    hasil = hasil.copy()
    hasil["alasan_judul"] = ""
    dipinjam = _dipinjam(svc, id_anggota)
    if len(dipinjam) == 0 or hasil.empty:
        return hasil

    idx_pinjam = svc.buku.index[svc.buku["id_buku"].isin(dipinjam)].to_numpy()
    if len(idx_pinjam) == 0:
        return hasil

    posisi = pd.Series(svc.buku.index, index=svc.buku["id_buku"])
    idx_rekom = posisi.loc[hasil["id_buku"]].to_numpy()

    sim = cosine_similarity(svc.matriks[idx_rekom], svc.matriks[idx_pinjam])
    terdekat = idx_pinjam[sim.argmax(axis=1)]
    hasil["alasan_judul"] = svc.buku.loc[terdekat, "judul"].to_numpy()
    return hasil