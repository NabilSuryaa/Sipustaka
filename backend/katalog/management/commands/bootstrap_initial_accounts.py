import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from katalog.models import Anggota, Users


INITIAL_ACCOUNTS = (
    ('admin', 'administrator', 'SIPUSTAKA_BOOTSTRAP_ADMIN_PASSWORD', None),
    ('kepala_perpus', 'kepala_perpustakaan', 'SIPUSTAKA_BOOTSTRAP_HEAD_PASSWORD', None),
    ('pustakawan', 'pustakawan', 'SIPUSTAKA_BOOTSTRAP_LIBRARIAN_PASSWORD', None),
    ('nabil', 'anggota', 'SIPUSTAKA_BOOTSTRAP_NABIL_PASSWORD', 'Nabil'),
    ('alia', 'anggota', 'SIPUSTAKA_BOOTSTRAP_ALIA_PASSWORD', 'Alia'),
)


class Command(BaseCommand):
    help = 'Create missing initial role accounts from Railway secret variables.'

    def handle(self, *args, **options):
        created = []
        preserved = []
        with transaction.atomic():
            for username, role, password_variable, member_name in INITIAL_ACCOUNTS:
                user = Users.objects.filter(username__iexact=username).first()
                if user and user.role != role:
                    raise CommandError(
                        f'Username "{username}" already exists with a different role.'
                    )

                if user is None:
                    password = os.environ.get(password_variable)
                    if not password:
                        raise CommandError(
                            f'Set the Railway secret {password_variable} for missing account "{username}".'
                        )
                    candidate = Users(username=username, role=role)
                    try:
                        validate_password(password, user=candidate)
                    except ValidationError as error:
                        raise CommandError(
                            f'{password_variable} does not meet the password policy: '
                            f'{" ".join(error.messages)}'
                        ) from error
                    user = Users.objects.create_user(
                        username=username,
                        password=password,
                        role=role,
                    )
                    created.append(username)
                else:
                    preserved.append(username)

                if member_name and not Anggota.objects.filter(id_user=user).exists():
                    member_code = f'DEMO-{username.upper()}'
                    if Anggota.objects.filter(kode_anggota=member_code).exists():
                        raise CommandError(
                            f'Member code "{member_code}" is already assigned to another record.'
                        )
                    Anggota.objects.create(
                        id_user=user,
                        kode_anggota=member_code,
                        nama=member_name,
                        jenis_anggota='Mahasiswa',
                        status_aktif=1,
                    )

        self.stdout.write(
            self.style.SUCCESS(
                f'Created {len(created)} account(s); preserved {len(preserved)} existing account(s).'
            )
        )
