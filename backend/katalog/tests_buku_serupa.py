"""Pengujian bagian "Buku serupa" di Detail Buku (FR009): unit dan black-box.

Memakai service tiruan agar hasilnya pasti. Dijalankan dengan Django:
    python manage.py test katalog.tests_buku_serupa --settings=sipustaka_project.test_settings
"""
from unittest.mock import patch

import pandas as pd
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from katalog.models import Anggota, Buku, KonfigurasiSistem, Peminjaman, Users
from ml.serupa import daftar_buku_serupa


class ServiceTiruan:
    def __init__(self, hasil=None, galat=None):
        self.hasil = hasil
        self.galat = galat

    def buku_serupa(self, id_buku, n=5):
        if self.galat:
            raise self.galat
        return self.hasil


def tabel(baris):
    return pd.DataFrame(baris, columns=["id_buku", "judul", "kategori", "skor"])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class DasarSerupa(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tabel_dibuat = []
        ada = set(connection.introspection.table_names())
        with connection.schema_editor() as editor:
            for model in (Buku, Users, Anggota, Peminjaman):
                if model._meta.db_table not in ada:
                    editor.create_model(model)
                    cls.tabel_dibuat.append(model)
                    ada.add(model._meta.db_table)

    @classmethod
    def tearDownClass(cls):
        if cls.tabel_dibuat:
            with connection.schema_editor() as editor:
                for model in reversed(cls.tabel_dibuat):
                    editor.delete_model(model)
        super().tearDownClass()

    def setUp(self):
        Peminjaman.objects.all().delete()
        Anggota.objects.all().delete()
        Users.objects.all().delete()
        Buku.objects.all().delete()
        KonfigurasiSistem.objects.get_or_create(pk=1)
        self.utama = Buku.objects.create(judul="Buku Utama", kategori="Komputer")
        self.b1 = Buku.objects.create(
            judul="Serupa Satu", penulis="Penulis A", kategori="Komputer", jumlah_tersedia=2)
        self.b2 = Buku.objects.create(
            judul="Serupa Dua", penulis="Penulis B", kategori="Komputer", jumlah_tersedia=0)
        user = Users.objects.create_user(username="agt1", password="x", role="anggota")
        Anggota.objects.create(id_user=user, kode_anggota="AGT-0001", nama="Anggota Uji", status_aktif=1)
        self.user = user

    def hasil_dua(self):
        return tabel([
            [self.b1.pk, "Serupa Satu", "Komputer", 0.83],
            [self.b2.pk, "Serupa Dua", "Komputer", 0.41],
        ])


class TestDaftarBukuSerupa(DasarSerupa):
    def test_s01_hasil_digabung_dengan_data_buku(self):
        """S01: dua buku serupa -> dua item, objek Buku asli, kemiripan 83 dan 41."""
        daftar = daftar_buku_serupa(self.utama.pk, service=ServiceTiruan(self.hasil_dua()))
        self.assertEqual([d["buku"].pk for d in daftar], [self.b1.pk, self.b2.pk])
        self.assertEqual([d["kemiripan"] for d in daftar], [83, 41])

    def test_s02_id_tidak_dikenal_model_menghasilkan_daftar_kosong(self):
        """S02: model melempar ValueError (id tidak ada di katalog model) -> []."""
        daftar = daftar_buku_serupa(1, service=ServiceTiruan(galat=ValueError("tidak ada")))
        self.assertEqual(daftar, [])

    def test_s03_kegagalan_model_tidak_menjatuhkan_halaman(self):
        """S03: model melempar error lain -> [] (tidak ada exception)."""
        daftar = daftar_buku_serupa(1, service=ServiceTiruan(galat=RuntimeError("uji")))
        self.assertEqual(daftar, [])

    def test_s04_skor_nol_dibuang(self):
        """S04: buku tanpa kemiripan (skor 0) tidak ditampilkan."""
        hasil = tabel([[self.b1.pk, "Serupa Satu", "Komputer", 0.0]])
        self.assertEqual(daftar_buku_serupa(1, service=ServiceTiruan(hasil)), [])

    def test_s05_buku_yang_tidak_ada_di_database_dilewati(self):
        """S05: id dari model yang tidak ada di tabel Buku dilewati, sisanya tetap tampil."""
        hasil = tabel([
            [999999, "Hantu", "Komputer", 0.9],
            [self.b1.pk, "Serupa Satu", "Komputer", 0.5],
        ])
        daftar = daftar_buku_serupa(1, service=ServiceTiruan(hasil))
        self.assertEqual([d["buku"].pk for d in daftar], [self.b1.pk])


class TestHalamanDetailBuku(DasarSerupa):
    def buka(self):
        self.client.force_login(self.user)
        return self.client.get(reverse('detail_buku', args=[self.utama.pk]))

    def test_h01_bagian_buku_serupa_tampil(self):
        """H01: Detail Buku -> 200, ada judul 'Buku serupa', judul dan tautan kedua buku,
        persen kemiripan, serta lencana Tersedia dan Dipinjam."""
        with patch("ml.views.get_service", return_value=ServiceTiruan(self.hasil_dua())):
            resp = self.buka()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Buku serupa")
        self.assertContains(resp, "Serupa Satu")
        self.assertContains(resp, "Serupa Dua")
        self.assertContains(resp, reverse('detail_buku', args=[self.b1.pk]))
        self.assertContains(resp, "Kemiripan 83%")
        self.assertContains(resp, "Tersedia")
        self.assertContains(resp, "Dipinjam")

    def test_h02_bagian_disembunyikan_bila_tidak_ada_hasil(self):
        """H02: tidak ada buku serupa -> Detail Buku tetap 200, bagian 'Buku serupa' tidak tampil."""
        with patch("ml.views.get_service", return_value=ServiceTiruan(tabel([]))):
            resp = self.buka()
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "Buku serupa")

    def test_h03_model_gagal_detail_buku_tetap_tampil(self):
        """H03: model error -> Detail Buku tetap 200 dan memuat judul buku, tanpa 'Buku serupa'."""
        with patch("ml.views.get_service", side_effect=RuntimeError("uji")):
            resp = self.buka()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Buku Utama")
        self.assertNotContains(resp, "Buku serupa")