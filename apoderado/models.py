from django.db import models
from django.db.models import Q
from django.conf import settings
from django.utils import timezone

from administrador.models import get_default_periodo_id, NACIONALIDADES, NACIONALIDAD_DEFAULT, etiqueta_nacionalidad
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
    nacionalidad = models.CharField(
        max_length=20,
        choices=NACIONALIDADES,
        default=NACIONALIDAD_DEFAULT,
        verbose_name="Nacionalidad",
    )
    foto = models.ImageField(
        upload_to='apoderados/%Y/%m/',
        blank=True,
        null=True,
        verbose_name="Foto de perfil",
        validators=[validar_imagen_perfil],
        help_text="Foto obligatoria del apoderado para validar el retiro.",
    )
    es_titular = models.BooleanField(default=False, help_text="True si tiene párvulos a cargo")
    # Solo las cuentas importadas pueden quedar sin foto hasta que administración
    # o el propio apoderado la suban. El alta manual sigue exigiendo foto.
    foto_pendiente = models.BooleanField(
        default=False,
        verbose_name="Foto pendiente de importación",
    )
    token_qr_actual = models.CharField(max_length=255, blank=True, null=True, unique=True)
    token_qr_expira = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name = "Apoderado / Autorizado"
        verbose_name_plural = "Apoderados y Autorizados"

    def save(self, *args, **kwargs):
        """Mantiene es_titular sincronizado con los párvulos realmente a cargo."""
        self.es_titular = self.hijos_a_cargo.exists() if self.pk else False
        super().save(*args, **kwargs)

    def refresh_es_titular(self):
        """Recalcula y persiste el estado sin reescribir los demás campos."""
        if not self.pk:
            self.es_titular = False
            return self.es_titular
        tiene_hijos = self.hijos_a_cargo.exists()
        if self.es_titular != tiene_hijos:
            self.es_titular = tiene_hijos
            type(self).objects.filter(pk=self.pk).update(es_titular=tiene_hijos)
        return self.es_titular

    def __str__(self):
        tipo = "Titular" if self.es_titular else "Tercero Autorizado"
        return f"{self.nombres} {self.apellidos} ({self.rut}) - {tipo}"


class AutorizacionRetiroManager(models.Manager):
    """Solo las autorizaciones que hoy habilitan un retiro."""

    def vigentes(self, fecha=None):
        fecha = fecha or timezone.localdate()
        return self.filter(revocada=False).filter(
            Q(fecha_vigencia__isnull=True) | Q(fecha_vigencia__gte=fecha)
        )


class AutorizacionRetiro(models.Model):
    """Relación entre párvulo y tercero autorizado, con vigencia y revocación."""

    parvulo = models.ForeignKey(
        'docente.Parvulo',
        on_delete=models.CASCADE,
        related_name='autorizaciones_retiro',
    )
    apoderado = models.ForeignKey(
        Apoderado,
        on_delete=models.CASCADE,
        related_name='autorizaciones_retiro',
    )
    # null = autorización histórica sin vencimiento (legacy) o sin fecha cargada.
    fecha_vigencia = models.DateField(
        null=True, blank=True, verbose_name="Vigente hasta"
    )
    revocada = models.BooleanField(default=False, verbose_name="Revocada")
    fecha_revocacion = models.DateTimeField(null=True, blank=True)
    motivo_revocacion = models.TextField(blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='autorizaciones_creadas',
    )

    objects = AutorizacionRetiroManager()

    class Meta:
        verbose_name = "Autorización de retiro"
        verbose_name_plural = "Autorizaciones de retiro"
        ordering = ['-creada']
        constraints = [
            models.UniqueConstraint(
                fields=['parvulo', 'apoderado'],
                name='uniq_autorizacion_parvulo_apoderado',
            )
        ]

    def __str__(self):
        return f'{self.apoderado} → {self.parvulo} ({self.estado})'

    @property
    def estado(self):
        if self.revocada:
            return 'Revocada'
        if self.fecha_vigencia is None:
            return 'Sin vencimiento'
        if self.fecha_vigencia < timezone.localdate():
            return 'Vencida'
        return 'Vigente'

    @property
    def vigente(self):
        if self.revocada:
            return False
        return (
            self.fecha_vigencia is None
            or self.fecha_vigencia >= timezone.localdate()
        )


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


class NotificacionApoderado(models.Model):
    """Bandeja in-app: cualquier cambio interno que afecte al apoderado."""

    class Tipos(models.TextChoices):
        PERFIL_ACTUALIZADO = 'PERFIL_ACTUALIZADO', 'Perfil actualizado'
        FICHA_ACTUALIZADA = 'FICHA_ACTUALIZADA', 'Ficha del párvulo actualizada'
        TITULAR_ASIGNADO = 'TITULAR_ASIGNADO', 'Asignado como apoderado titular'
        TITULAR_CAMBIADO = 'TITULAR_CAMBIADO', 'Apoderado titular cambiado'
        AUTORIZADO_ALTA = 'AUTORIZADO_ALTA', 'Autorizado para retiro asignado'
        AUTORIZADO_REVOCACION = 'AUTORIZADO_REVOCACION', 'Autorizado para retiro revocado'
        AUTORIZADO_ASIGNADO = 'AUTORIZADO_ASIGNADO', 'Fuiste autorizado para retiro'
        AUTORIZADO_REVOCADO = 'AUTORIZADO_REVOCADO', 'Te revocaron la autorización'
        RETIRO_REGISTRADO = 'RETIRO_REGISTRADO', 'Retiro registrado'
        CUENTA_CREADA = 'CUENTA_CREADA', 'Cuenta creada'
        FOTO_PENDIENTE = 'FOTO_PENDIENTE', 'Foto de perfil pendiente'
        EMERGENCIA = 'EMERGENCIA', 'Emergencia del establecimiento'

    destinatario = models.ForeignKey(
        Apoderado, on_delete=models.CASCADE, related_name='notificaciones'
    )
    tipo = models.CharField(max_length=30, choices=Tipos.choices)
    titulo = models.CharField(max_length=120)
    mensaje = models.TextField()
    leido = models.BooleanField(default=False)
    leido_en = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(default=timezone.now, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificaciones_creadas',
    )
    parvulo = models.ForeignKey(
        'docente.Parvulo',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificaciones_apoderado',
    )
    retiro = models.ForeignKey(
        'recepcion.Retiro',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notificaciones_apoderado',
    )
    url = models.CharField(max_length=200, blank=True)
    clave = models.CharField(max_length=120, blank=True, unique=True)
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='notificaciones_apoderado',
    )

    class Meta:
        verbose_name = "Notificación del apoderado"
        verbose_name_plural = "Notificaciones de apoderados"
        ordering = ['-creado']
        indexes = [models.Index(fields=['destinatario', 'leido', 'creado'])]

    def __str__(self):
        return f'{self.get_tipo_display()} · {self.destinatario} ({self.creado:%d/%m/%Y})'