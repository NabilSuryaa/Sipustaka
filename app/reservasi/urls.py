from django.urls import path

from . import views

urlpatterns = [
    path('kelola-reservasi/', views.kelola_reservasi, name='kelola_reservasi'),
    path('kelola-reservasi/selesai/<int:id_reservasi>/', views.aksi_selesaikan, name='aksi_selesaikan'),
    path('kelola-reservasi/batal/<int:id_reservasi>/', views.aksi_batalkan, name='aksi_batalkan'),
    path('kelola-reservasi/kedaluwarsa/', views.aksi_kedaluwarsa, name='aksi_kedaluwarsa'),
]