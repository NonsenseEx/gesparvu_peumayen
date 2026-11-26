from django.db import models
from django.conf import settings
from administrador.models import get_default_periodo_id
from administrador.validators import validar_imagen_perfil

class Apoderado(models.Model):
    # Opcional si el apoderado tiene cuenta web en el sistema
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, 
        on_delete=models.PROTECT, 
        null=True, 
        blank=True,
        related_name='perfil_apoderado'
    )
    rut = models.CharField(max_length=12, unique=True, verbose_name="RUN")
    nombres = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=100)
    telefono_contacto = models.CharField(max_length=15)
    foto = models.ImageField(
        upload_to='apoderados/%Y/%m/',
        blank=True,
        null=True,
        verbose_name="Foto de perfil",
        validators=[validar_imagen_perfil],
        help_text="Foto obligatoria del apoderado para validar el retiro.",
    )
    es_titular = models.BooleanField(default=True, help_text="False si es un tercero autorizado")
    token_qr_actual = models.CharField(max_length=255, blank=True, null=True, unique=True)
    token_qr_expira = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name = "Apoderado / Autorizado"
        verbose_name_plural = "Apoderados y Autorizados"

    def __str__(self):
        tipo = "Titular" if self.es_titular else "Tercero Autorizado"
        return f"{self.nombres} {self.apellidos} ({self.rut}) - {tipo}"


class AvisoRetiro(models.Model):
    """Aviso interno para el titular cuando se concreta un retiro de su párvulo."""

    retiro = models.OneToOneField(
        'recepcion.Retiro', on_delete=models.CASCADE, related_name='aviso'
    )
    destinatario = models.ForeignKey(
        Apoderado, on_delete=models.CASCADE, related_name='avisos_recibidos'
    )
    leido = models.BooleanField(default=False)
    creado = models.DateTimeField(auto_now_add=True)
    # Período escolar al que pertenece el aviso (multianualidad).
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='avisos_retiro',
    )

    class Meta:
        verbose_name = "Aviso de retiro"
        verbose_name_plural = "Avisos de retiro"
        ordering = ['-creado']

    def __str__(self):
        estado = "leído" if self.leido else "sin leer"
        return f"Aviso de retiro de {self.destinatario} ({estado})"