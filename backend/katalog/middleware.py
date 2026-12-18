from django.contrib import messages
from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin


class RequirePasswordChangeMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, 'user', None)
        if (
            user is None
            or not user.is_authenticated
            or not getattr(user, 'must_change_password', False)
        ):
            return None

        match = getattr(request, 'resolver_match', None)
        if match and match.url_name in {'profil_anggota', 'logout'}:
            return None

        messages.warning(
            request,
            'Demi keamanan, ganti sandi sementara sebelum menggunakan aplikasi.',
        )
        return redirect('profil_anggota')
