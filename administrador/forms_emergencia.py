"""Formularios del módulo de emergencia."""
from django import forms

from administrador.models import (
    BloqueoAsistencia,
    ContactoEmergenciaDirectorio,
    EmergenciaPISE,
    salas_choices,
)
from docente.models import Parvulo


class DeclararEmergenciaForm(forms.Form):
    tipo_emergencia = forms.ChoiceField(
        choices=EmergenciaPISE.TiposEmergencia.choices,
        label='Tipo de emergencia',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    descripcion = forms.CharField(
        label='Descripción / instrucciones',
        required=False,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Describe brevemente la situación y las instrucciones inmediatas.',
                'maxlength': 1000,
            }
        ),
    )
    bloquear_asistencia = forms.BooleanField(
        label='Bloquear la asistencia de hoy',
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        help_text='Impide nuevos marcajes mientras la emergencia esté activa.',
    )

    def clean(self):
        datos = super().clean()
        if (
            datos.get('tipo_emergencia')
            in (
                EmergenciaPISE.TiposEmergencia.VIOLENCIA,
                EmergenciaPISE.TiposEmergencia.OTRO,
            )
            and not (datos.get('descripcion') or '').strip()
        ):
            self.add_error(
                'descripcion',
                'Describe la situación para este tipo de emergencia.',
            )
        return datos


class FinalizarEmergenciaForm(forms.Form):
    desbloquear = forms.BooleanField(
        label='Habilitar nuevamente la asistencia de hoy',
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )


class BloqueoAsistenciaForm(forms.Form):
    motivo = forms.ChoiceField(
        choices=BloqueoAsistencia.Motivos.choices,
        label='Motivo',
        initial=BloqueoAsistencia.Motivos.CIERRE,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'}),
    )
    detalle = forms.CharField(
        label='Detalle',
        required=False,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control form-control-sm',
                'rows': 2,
                'placeholder': 'Motivo del bloqueo (opcional).',
            }
        ),
    )


class ContactoEmergenciaDirectorioForm(forms.ModelForm):
    class Meta:
        model = ContactoEmergenciaDirectorio
        fields = [
            'tipo',
            'nombre',
            'institucion',
            'cargo',
            'telefono',
            'telefono_alternativo',
            'email',
            'direccion',
            'notas',
            'activo',
            'orden',
        ]
        widgets = {
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'institucion': forms.TextInput(attrs={'class': 'form-control'}),
            'cargo': forms.TextInput(attrs={'class': 'form-control'}),
            'telefono': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': '+56 9 1234 5678'}
            ),
            'telefono_alternativo': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'direccion': forms.TextInput(attrs={'class': 'form-control'}),
            'notas': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'activo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'orden': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }


class ContactoParvuloEmergenciaForm(forms.Form):
    """Edición rápida de los contactos de un párvulo desde el panel."""

    contacto_emergencia_nombre = forms.CharField(
        label='Nombre del contacto',
        required=False,
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    contacto_emergencia_telefono = forms.CharField(
        label='Teléfono del contacto',
        required=False,
        max_length=20,
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': '+56 9 1234 5678'}
        ),
    )
    contacto_emergencia_parentesco = forms.CharField(
        label='Parentesco',
        required=False,
        max_length=50,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    titular_telefono = forms.CharField(
        label='Teléfono del titular',
        required=False,
        max_length=15,
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': '+56 9 1234 5678'}
        ),
    )

    def clean_contacto_emergencia_telefono(self):
        return (self.cleaned_data.get('contacto_emergencia_telefono') or '').strip()

    def clean_titular_telefono(self):
        return (self.cleaned_data.get('titular_telefono') or '').strip()


class ComunicadoEmergenciaForm(forms.Form):
    ALCANCES = (
        ('PRESENTES', 'Párvulos presentes hoy'),
        ('SALA', 'Una sala completa'),
        ('PARVULO', 'Un párvulo específico'),
        ('DIRECTORIO', 'Directorio institucional'),
    )

    alcance = forms.ChoiceField(
        choices=ALCANCES,
        label='Destinatarios',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    sala = forms.ChoiceField(
        choices=(),
        label='Sala',
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    parvulo = forms.ModelChoiceField(
        queryset=Parvulo.objects.none(),
        label='Párvulo',
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    canal = forms.ChoiceField(
        choices=(
            ('WHATSAPP', 'WhatsApp'),
            ('SMS', 'SMS'),
            ('LLAMADA', 'Llamada'),
            ('EMAIL', 'Correo electrónico'),
        ),
        label='Canal',
        initial='WHATSAPP',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    mensaje = forms.CharField(
        label='Mensaje',
        max_length=1000,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control',
                'rows': 4,
                'maxlength': 1000,
                'placeholder': (
                    'Estimado/a {nombre}: se declaró una emergencia en el '
                    'establecimiento. Estamos aplicando el protocolo de seguridad.'
                ),
            }
        ),
        help_text='Puedes usar {nombre} y {parvulo} para personalizar el mensaje.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['sala'].choices = [('', 'Selecciona una sala')] + salas_choices()
        self.fields['parvulo'].queryset = Parvulo.objects.filter(
            activo=True
        ).order_by('apellido', 'nombre')

    def clean(self):
        datos = super().clean()
        if datos.get('alcance') == 'SALA' and not datos.get('sala'):
            self.add_error('sala', 'Selecciona la sala del comunicado.')
        if datos.get('alcance') == 'PARVULO' and not datos.get('parvulo'):
            self.add_error('parvulo', 'Selecciona el párvulo del comunicado.')
        return datos
