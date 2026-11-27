"""Formularios del portal del apoderado."""
from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from administrador.models import Usuario
from administrador.validators import validar_imagen_perfil
from docente.models import InformacionImportante, Parvulo

from .models import Apoderado, AutorizacionRetiro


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


def autorizados_vigentes(parvulo):
    """Autorizaciones que hoy habilitan retiro (incluye legado sin vencimiento)."""
    return AutorizacionRetiro.objects.vigentes().filter(parvulo=parvulo)


def apoderados_habilitados_para_retiro(parvulo):
    """Apoderados registrados que pueden ser autorizados para retiro.

    Quienes están revocados o vencidos vuelven a aparecer para poder
    reactivar su autorización con una fecha nueva.
    """
    excluidos = {parvulo.apoderado_titular_id}
    excluidos.update(autorizados_vigentes(parvulo).values_list('apoderado_id', flat=True))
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
    fecha_vigencia = forms.DateField(
        label="Vigente hasta",
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        help_text="Debe ser una fecha futura, con un máximo de 1 año.",
    )

    def __init__(self, *args, parvulo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.parvulo = parvulo
        hoy = timezone.localdate()
        self.fields['fecha_vigencia'].widget.attrs.update({
            'min': hoy.isoformat(),
            'max': (hoy + timedelta(days=365)).isoformat(),
        })
        if parvulo is not None:
            self.fields['apoderado'].queryset = apoderados_habilitados_para_retiro(parvulo)

    def clean_fecha_vigencia(self):
        fecha = self.cleaned_data.get('fecha_vigencia')
        if fecha is None:
            return fecha
        hoy = timezone.localdate()
        if fecha < hoy:
            raise ValidationError('La fecha de vigencia no puede ser pasada.')
        if fecha > hoy + timedelta(days=365):
            raise ValidationError('La vigencia máxima es de 1 año.')
        return fecha

    def clean(self):
        cleaned = super().clean()
        apoderado = cleaned.get('apoderado')
        if apoderado is None or self.parvulo is None:
            return cleaned
        if autorizados_vigentes(self.parvulo).filter(apoderado=apoderado).exists():
            self.add_error('apoderado', 'Este apoderado ya está autorizado para retirar al párvulo.')
        elif autorizados_vigentes(self.parvulo).count() >= 3:
            self.add_error('apoderado', 'Este párvulo ya tiene 3 autorizados vigentes.')
        return cleaned
