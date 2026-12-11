from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import Anggota, PasswordResetRequest, Users


class LoginForm(forms.Form):
    identifier = forms.CharField(
        label='Username',
        max_length=255,
        widget=forms.TextInput(attrs={'autocomplete': 'username', 'class': 'form-control'}),
    )
    password = forms.CharField(
        label='Kata sandi',
        strip=False,
        widget=forms.PasswordInput(attrs={'autocomplete': 'current-password', 'class': 'form-control'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs['aria-describedby'] = f'id_{name}-error'


class MemberRegistrationForm(forms.Form):
    JENIS_ANGGOTA_CHOICES = (
        ('mahasiswa', 'Mahasiswa'),
        ('dosen', 'Dosen'),
    )

    username = forms.CharField(
        label='Username',
        max_length=255,
        widget=forms.TextInput(attrs={'autocomplete': 'username', 'class': 'form-control'}),
    )
    kode_anggota = forms.CharField(
        label='NIM / NIP',
        max_length=50,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    nama = forms.CharField(
        label='Nama lengkap',
        max_length=255,
        widget=forms.TextInput(attrs={'autocomplete': 'name', 'class': 'form-control'}),
    )
    jenis_anggota = forms.ChoiceField(
        label='Jenis anggota',
        choices=JENIS_ANGGOTA_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    email = forms.EmailField(
        label='Email',
        max_length=255,
        widget=forms.EmailInput(attrs={'autocomplete': 'email', 'class': 'form-control'}),
    )
    no_hp = forms.CharField(
        label='Nomor HP (opsional)',
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'autocomplete': 'tel', 'class': 'form-control'}),
    )
    password1 = forms.CharField(
        label='Kata sandi',
        strip=False,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password', 'class': 'form-control'}),
    )
    password2 = forms.CharField(
        label='Ulangi kata sandi',
        strip=False,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password', 'class': 'form-control'}),
    )

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if Users.objects.filter(username__iexact=username).exists():
            raise ValidationError('Username sudah digunakan.')
        return username

    def clean_kode_anggota(self):
        kode_anggota = self.cleaned_data['kode_anggota'].strip()
        if Anggota.objects.filter(kode_anggota__iexact=kode_anggota).exists():
            raise ValidationError('NIM / NIP sudah terdaftar.')
        return kode_anggota

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')

        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'Kata sandi tidak sama.')
        if password1:
            try:
                validate_password(password1)
            except ValidationError as error:
                self.add_error('password1', error)
        return cleaned_data

    def save(self):
        user = Users.objects.create_user(
            username=self.cleaned_data['username'],
            password=self.cleaned_data['password1'],
            role='anggota',
        )
        Anggota.objects.create(
            id_user=user,
            kode_anggota=self.cleaned_data['kode_anggota'],
            nama=self.cleaned_data['nama'].strip(),
            jenis_anggota=self.cleaned_data['jenis_anggota'],
            email=self.cleaned_data['email'].strip(),
            no_hp=self.cleaned_data['no_hp'].strip(),
            status_aktif=1,
        )
        return user


class StaffAccountForm(forms.Form):
    ROLE_CHOICES = (
        ('pustakawan', 'Pustakawan'),
        ('administrator', 'Administrator'),
        ('kepala_perpustakaan', 'Kepala Perpustakaan'),
    )

    username = forms.CharField(
        label='Username',
        max_length=255,
        widget=forms.TextInput(attrs={
            'autocomplete': 'username',
            'class': 'form-control',
        }),
    )
    role = forms.ChoiceField(
        label='Peran akun',
        choices=ROLE_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    password1 = forms.CharField(
        label='Kata sandi awal',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'new-password',
            'class': 'form-control',
        }),
    )
    password2 = forms.CharField(
        label='Ulangi kata sandi',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'new-password',
            'class': 'form-control',
        }),
    )

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if Users.objects.filter(username__iexact=username).exists():
            raise ValidationError('Username sudah digunakan.')
        return username

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')

        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'Kata sandi tidak sama.')
        if password1:
            try:
                validate_password(password1)
            except ValidationError as error:
                self.add_error('password1', error)
        return cleaned_data

    def save(self):
        return Users.objects.create_user(
            username=self.cleaned_data['username'],
            password=self.cleaned_data['password1'],
            role=self.cleaned_data['role'],
        )


class AdminSetPasswordForm(forms.Form):
    password1 = forms.CharField(
        label='Kata sandi baru',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'new-password',
            'class': 'form-control form-control-sm',
        }),
    )
    password2 = forms.CharField(
        label='Ulangi kata sandi baru',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'new-password',
            'class': 'form-control form-control-sm',
        }),
    )

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password1(self):
        password = self.cleaned_data['password1']
        validate_password(password, user=self.user)
        return password

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'Konfirmasi kata sandi baru tidak sama.')
        return cleaned_data


class PasswordResetRequestForm(forms.ModelForm):
    class Meta:
        model = PasswordResetRequest
        fields = ('identifier',)
        labels = {'identifier': 'NIM / NIP / Email / Username / Nama anggota'}
        widgets = {
            'identifier': forms.TextInput(attrs={
                'autocomplete': 'username',
                'class': 'form-control',
            }),
        }


class PasswordResetConfirmForm(forms.Form):
    password1 = forms.CharField(
        label='Kata sandi baru',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'new-password',
            'class': 'form-control',
        }),
    )
    password2 = forms.CharField(
        label='Ulangi kata sandi baru',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'autocomplete': 'new-password',
            'class': 'form-control',
        }),
    )

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password1(self):
        password = self.cleaned_data['password1']
        validate_password(password, self.user)
        return password

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'Kata sandi tidak sama.')
        return cleaned_data

    def save(self):
        self.user.set_password(self.cleaned_data['password1'])
        self.user.save(update_fields=('password',))
        return self.user
