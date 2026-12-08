from django.contrib.auth.tokens import PasswordResetTokenGenerator

from .models import Anggota


class MemberPasswordResetTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        value = super()._make_hash_value(user, timestamp)
        member_email = Anggota.objects.filter(
            id_user_id=user.pk,
        ).values_list('email', flat=True).first() or ''
        return f'{value}{member_email}'


password_reset_token = MemberPasswordResetTokenGenerator()
