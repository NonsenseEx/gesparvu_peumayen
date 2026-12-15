"""Formularios del módulo docente: perfil y observaciones personales."""
from django import forms

from administrador.forms import validar_password_estricta
from administrador.models import Usuario

from .models import ObservacionPersonal


class PerfilDocenteForm(forms.ModelForm):
    """Edición de los datos personales del docente, sin cambiar su RUN ni rol."""

    password1 = forms.CharField(
        label="Nueva contraseña",
        required=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        help_text="Déjala en blanco para conservar la contraseña actual.",
    )
    password2 = forms.CharField(
        label="Confirmar nueva contraseña",
        required=False,
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
    )

    class Meta:
        model = Usuario
        fields = ['first_name', 'last_name', 'email', 'telefono', 'foto']
        labels = {
            'first_name': 'Nombres',
            'last_name': 'Apellidos',
            'email': 'Correo electrónico',
            'telefono': 'Teléfono',
        }
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'foto': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        }

    def clean_password1(self):
        password = self.cleaned_data.get('password1') or ''
        if password:
            validar_password_estricta(password)
        return password

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get('password1')
        password2 = cleaned_data.get('password2')
        if password1 and password1 != password2:
            self.add_error('password2', 'Las contraseñas no coinciden.')
        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password1')
        if password:
            user.set_password(password)
        if commit:
            user.save()
        return user


class ObservacionPersonalForm(forms.ModelForm):
    """Ficha de observación personal: hora, gravedad, descripción y sugerencia."""

    class Meta:
        model = ObservacionPersonal
        fields = ['fecha', 'hora', 'gravedad', 'descripcion', 'sugerencia']
        labels = {
            'fecha': 'Fecha',
            'hora': 'Hora',
            'gravedad': 'Gravedad',
            'descripcion': 'Descripción',
            'sugerencia': 'Sugerencia',
        }
        widgets = {
            'fecha': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'hora': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'gravedad': forms.Select(attrs={'class': 'form-select'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'sugerencia': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
