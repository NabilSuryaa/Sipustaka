from django.contrib import admin

from .models import PasswordResetRequest, Feedback, UlasanBuku


@admin.register(PasswordResetRequest)
class PasswordResetRequestAdmin(admin.ModelAdmin):
    list_display = ('identifier', 'requested_at', 'status')
    list_filter = ('status', 'requested_at')
    search_fields = ('identifier',)
    readonly_fields = ('requested_at',)


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ('kode_tiket', 'kategori', 'rating', 'status', 'prioritas', 'created_at')
    list_filter = ('status', 'prioritas', 'kategori')
    search_fields = ('kode_tiket', 'nama', 'email', 'pesan')


@admin.register(UlasanBuku)
class UlasanBukuAdmin(admin.ModelAdmin):
    list_display = ('id_buku', 'id_anggota', 'rating', 'status', 'terverifikasi', 'jumlah_laporan')
    list_filter = ('status', 'terverifikasi')
