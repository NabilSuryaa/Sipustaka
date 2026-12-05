"""Status Tersedia/Dipinjam sebuah buku.

Mencoba membaca jumlah_tersedia dari model Buku milik Devita (app katalog).
Selama tabel itu belum ada di database Django, fungsi mengembalikan None
dan halaman tidak menampilkan lencana status. Tidak ada data karangan.
"""

def status_ketersediaan(daftar_id_buku):
    """Kembalikan {id_buku: True/False}, atau None bila database belum siap."""
    try:
        from katalog.models import Buku

        data = Buku.objects.filter(id_buku__in=daftar_id_buku).values_list("id_buku", "jumlah_tersedia")
        hasil = {i: (j>0) for i, j in data}
        return hasil or None
    except Exception:
        return None