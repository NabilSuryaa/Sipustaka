from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('ml.urls')),
    path('', include('katalog.urls')),
    path('', include('rekomendasi.urls')),
    path('', include('reservasi.urls')),
]