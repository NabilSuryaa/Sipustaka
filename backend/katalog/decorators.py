from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.shortcuts import render


def _forbidden(request):
    return render(request, '403.html', status=403)


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if request.user.role not in roles:
                return _forbidden(request)
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


class RoleRequiredMixin:
    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if request.user.role not in self.allowed_roles:
            return _forbidden(request)
        return super().dispatch(request, *args, **kwargs)
