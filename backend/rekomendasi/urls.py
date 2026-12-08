from django.urls import path
from . import views

urlpatterns = [
    path("rekomendasi/<int:id_anggota>/", views.halaman_rekomendasi, name="halaman_rekomendasi"),

]