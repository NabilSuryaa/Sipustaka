"""Alasan per buku dan minat utama untuk hasil rekomendasi."""

import pandas as pd
from sklearn.metrics.pairwise import cosine_similarity


def _buku_yang_pernah_dipinjam(service, id_anggota):
    return service.pinjam.loc[
        service.pinjam['id_anggota'] == id_anggota,
        'id_buku',
    ].unique()


def minat_utama(service, id_anggota, jumlah=3):
    """Kategori yang paling sering dipinjam anggota."""
    ids_buku = _buku_yang_pernah_dipinjam(service, id_anggota)
    kategori = service.buku.loc[
        service.buku['id_buku'].isin(ids_buku),
        'kategori',
    ].dropna()
    return kategori.value_counts().head(jumlah).index.tolist()


def tambah_alasan(service, id_anggota, hasil):
    """Tandai buku rekomendasi dengan buku pinjaman anggota yang paling mirip."""
    hasil = hasil.copy()
    hasil['alasan_judul'] = ''
    ids_buku = _buku_yang_pernah_dipinjam(service, id_anggota)
    if len(ids_buku) == 0 or hasil.empty:
        return hasil

    posisi_pinjam = service.buku.index[
        service.buku['id_buku'].isin(ids_buku)
    ].to_numpy()
    if len(posisi_pinjam) == 0:
        return hasil

    posisi_per_id = pd.Series(
        service.buku.index,
        index=service.buku['id_buku'],
    )
    posisi_rekomendasi = posisi_per_id.loc[hasil['id_buku']].to_numpy()
    kemiripan = cosine_similarity(
        service.matriks[posisi_rekomendasi],
        service.matriks[posisi_pinjam],
    )
    terdekat = posisi_pinjam[kemiripan.argmax(axis=1)]
    hasil['alasan_judul'] = service.buku.loc[terdekat, 'judul'].to_numpy()
    return hasil
