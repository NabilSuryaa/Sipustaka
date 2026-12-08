from django.contrib.auth.backends import BaseBackend
from django.db.models import Q

from .models import Anggota, Users


class MemberAuthenticationBackend(BaseBackend):
    allowed_roles = {'anggota', 'pustakawan', 'administrator', 'kepala_perpustakaan'}

    def get_candidate(self, identifier):
        identifier = (identifier or '').strip()
        if not identifier:
            return None

        member_user_ids = Anggota.objects.filter(
            Q(kode_anggota__iexact=identifier) | Q(email__iexact=identifier),
            id_user__isnull=False,
        ).values_list('id_user_id', flat=True)
        candidates = Users.objects.filter(
            Q(username__iexact=identifier) | Q(pk__in=member_user_ids)
        ).distinct()[:2]
        candidates = list(candidates)
        return candidates[0] if len(candidates) == 1 else None

    def authenticate(self, request, username=None, password=None, identifier=None, **kwargs):
        candidate = self.get_candidate(identifier or username)
        if (
            candidate is None
            or candidate.role not in self.allowed_roles
            or not candidate.is_active
            or not password
            or not candidate.check_password(password)
        ):
            return None
        return candidate

    def get_user(self, user_id):
        try:
            user = Users.objects.get(pk=user_id)
        except Users.DoesNotExist:
            return None
        if user.role not in self.allowed_roles or not user.is_active:
            return None
        return user
