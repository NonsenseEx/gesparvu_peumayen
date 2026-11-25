"""Formularios del portal del apoderado."""
from django import forms
from django.core.exceptions import ValidationError

from administrador.models import Usuario
from administrador.validators import validar_imagen_perfil
from docente.models import InformacionImportante, Parvulo

from .models import Apoderado


class ParvuloApoderadoForm(forms.ModelForm):
    """Edición acotada de la ficha: el apoderado no cambia datos de identidad."""

    class Meta:
        model = Parvulo
        fields = [
            'foto',
            'detalles_medicos',
            'contacto_emergencia_nombre',
            'contacto_emergencia_telefono',
            'contacto_emergencia_parentesco',
        ]
        widgets = {
            'foto': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'detalles_medicos': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'contacto_emergencia_nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'contacto_emergencia_telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'contacto_emergencia_parentesco': forms.TextInput(attrs={'class': 'form-control'}),
        }
        labels = {
            'foto': 'Foto del párvulo',
            'detalles_medicos': 'Alergias o condiciones de salud',
            'contacto_emergencia_nombre': 'Nombre del contacto de emergencia',
            'contacto_emergencia_telefono': 'Teléfono del contacto de emergencia',
            'contacto_emergencia_parentesco': 'Parentesco del contacto de emergencia',
        }

    def clean_foto(self):
        foto = self.cleaned_data.get('foto')
        if foto:
            validar_imagen_perfil(foto)
        return foto


class InformacionImportanteForm(forms.ModelForm):
    """Antecedente enviado por el titular para el historial del párvulo."""

    class Meta:
        model = InformacionImportante
        fields = ['fecha', 'hora', 'asunto', 'descripcion']
        widgets = {
            'fecha': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'hora': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'asunto': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'Ej. Cambio de medicación'}
            ),
            'descripcion': forms.Textarea(
                attrs={'class': 'form-control', 'rows': 4}
            ),
        }
        labels = {
            'fecha': 'Fecha',
            'hora': 'Hora',
            'asunto': 'Asunto',
            'descripcion': 'Descripción',
        }


def apoderados_habilitados_para_retiro(parvulo):
    """Devuelve los apoderados registrados que pueden ser autorizados para retiro."""
    excluidos = {parvulo.apoderado_titular_id}
    excluidos.update(parvulo.terceros_autorizados.values_list('id', flat=True))
    return Apoderado.objects.filter(
        es_titular=False,
        usuario__isnull=False,
        usuario__rol=Usuario.Roles.APODERADO,
        usuario__is_active=True,
    ).exclude(foto='').exclude(pk__in=excluidos).order_by('nombres', 'apellidos')


class AutorizadoForm(forms.Form):
    """Asigna un usuario registrado como autorizado de retiro del párvulo."""

    apoderado = forms.ModelChoiceField(
        queryset=Apoderado.objects.none(),
        label="Apoderado autorizado",
        empty_label="Selecciona un apoderado registrado",
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, parvulo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.parvulo = parvulo
        if parvulo is not None:
            self.fields['apoderado'].queryset = apoderados_habilitados_para_retiro(parvulo)

    def clean_apoderado(self):
        apoderado = self.cleaned_data.get('apoderado')
        if apoderado is None:
            return apoderado
        if self.parvulo is None:
            raise ValidationError('No se identificó el párvulo.')
        if self.parvulo.terceros_autorizados.count() >= 3:
            raise ValidationError('Este párvulo ya tiene 3 autorizados registrados.')
        return apoderado
