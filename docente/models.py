from django.db import models
from django.conf import settings
from django.utils import timezone
from datetime import date
from administrador.models import Usuario, etiqueta_sala, get_default_periodo_id, NACIONALIDADES, NACIONALIDAD_DEFAULT, etiqueta_nacionalidad
from administrador.validators import validar_imagen_perfil

class Parvulo(models.Model):
    class Niveles(models.TextChoices):
        SALA_CUNA = 'SALA_CUNA', 'Sala Cuna'
        NIVEL_MEDIO = 'NIVEL_MEDIO', 'Nivel Medio'
        TRANSICION = 'TRANSICION', 'Transición'

    class Estados(models.TextChoices):
        AUSENTE = 'AUSENTE', 'Ausente'
        PRESENTE = 'PRESENTE', 'Presente en Aula'
        EN_VERIFICACION = 'EN_VERIFICACION', 'En Proceso de Retiro'
        RETIRADO = 'RETIRADO', 'Retirado del Establecimiento'

    rut = models.CharField(max_length=12, unique=True)
    nombre = models.CharField(max_length=80)
    apellido = models.CharField(max_length=80)
    fecha_nacimiento = models.DateField()
    nacionalidad = models.CharField(
        max_length=20,
        choices=NACIONALIDADES,
        default=NACIONALIDAD_DEFAULT,
        verbose_name="Nacionalidad",
    )
    sala_nivel = models.CharField(max_length=20, choices=Niveles.choices)
    sala = models.ForeignKey(
        'administrador.Sala',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        db_column='sala',
        related_name='parvulos',
        verbose_name="Sala",
        help_text="Sala vigente del párvulo; se puede cambiar en la promoción.",
    )
    activo = models.BooleanField(default=True, verbose_name="Párvulo activo")
    estado_actual = models.CharField(max_length=20, choices=Estados.choices, default=Estados.AUSENTE)
    foto = models.ImageField(
        upload_to='parvulos/%Y/%m/',
        blank=True,
        null=True,
        verbose_name="Foto del párvulo",
        validators=[validar_imagen_perfil],
        help_text="Foto del niño para verificar visualmente su retiro.",
    )
    detalles_medicos = models.TextField(blank=True, help_text="Alergias o condiciones de salud")

    # Contacto de emergencia principal
    contacto_emergencia_nombre = models.CharField(
        max_length=150, blank=True, verbose_name="Nombre contacto de emergencia"
    )
    contacto_emergencia_telefono = models.CharField(
        max_length=20, blank=True, verbose_name="Teléfono contacto de emergencia"
    )
    contacto_emergencia_parentesco = models.CharField(
        max_length=50, blank=True, verbose_name="Parentesco"
    )

    # Relación con el apoderado legal
    apoderado_titular = models.ForeignKey(
        'apoderado.Apoderado', 
        on_delete=models.PROTECT, 
        related_name='hijos_a_cargo'
    )
    # Límite normativo de hasta 3 terceros autorizados.
    # El modelo intermedio guarda vigencia, revocación y auditoría de cada alta.
    terceros_autorizados = models.ManyToManyField(
        'apoderado.Apoderado',
        blank=True,
        related_name='parvulos_autorizados',
        through='apoderado.AutorizacionRetiro',
    )

    class Meta:
        verbose_name = "Párvulo"
        verbose_name_plural = "Párvulos"

    def save(self, *args, **kwargs):
        """Sincroniza es_titular del apoderado anterior y del nuevo."""
        titular_anterior_id = None
        if self.pk:
            titular_anterior_id = type(self).objects.filter(pk=self.pk).values_list(
                'apoderado_titular_id', flat=True
            ).first()

        super().save(*args, **kwargs)

        from apoderado.models import Apoderado
        ids = {self.apoderado_titular_id}
        if titular_anterior_id:
            ids.add(titular_anterior_id)
        for apoderado in Apoderado.objects.filter(pk__in=ids):
            apoderado.refresh_es_titular()

    def delete(self, *args, **kwargs):
        """Al eliminar, el titular anterior deja de tener este párvulo."""
        titular_id = self.apoderado_titular_id
        resultado = super().delete(*args, **kwargs)
        if titular_id:
            from apoderado.models import Apoderado
            apoderado = Apoderado.objects.filter(pk=titular_id).first()
            if apoderado is not None:
                apoderado.refresh_es_titular()
        return resultado

    def __str__(self):
        return f"{self.nombre} {self.apellido} ({self.sala_nivel})"

    @property
    def get_sala_display(self):
        """Compatibilidad con plantillas: etiqueta de la sala vigente."""
        return str(self.sala) if self.sala_id else ''

    @property
    def edad(self):
        hoy = date.today()
        return hoy.year - self.fecha_nacimiento.year - (
            (hoy.month, hoy.day) < (self.fecha_nacimiento.month, self.fecha_nacimiento.day)
        )


class BloqueAsistencia(models.Model):
    """Franja horaria de una hora usada para registrar la asistencia."""

    class Tipos(models.TextChoices):
        MATUTINO = 'MATUTINO', 'Matutino'
        VESPERTINO = 'VESPERTINO', 'Vespertino'

    codigo = models.CharField(max_length=10, unique=True)
    tipo = models.CharField(max_length=10, choices=Tipos.choices)
    inicio = models.TimeField()
    fin = models.TimeField()
    orden = models.PositiveSmallIntegerField()

    class Meta:
        verbose_name = 'Bloque horario de asistencia'
        verbose_name_plural = 'Bloques horarios de asistencia'
        ordering = ['orden']

    def __str__(self):
        return f'{self.get_tipo_display()} {self.etiqueta}'

    @property
    def etiqueta(self):
        return f'{self.inicio.strftime("%H:%M")} - {self.fin.strftime("%H:%M")}'


def get_bloque_actual_id():
    """Bloque por defecto: el correspondiente a la hora local actual."""
    from .bloques import bloque_para_hora

    bloque, _ = bloque_para_hora()
    return bloque.pk if bloque else None


class Asistencia(models.Model):
    class EstadosAsistencia(models.TextChoices):
        PRESENTE = 'PRESENTE', 'Presente'
        AUSENTE = 'AUSENTE', 'Ausente'
        JUSTIFICADO = 'JUSTIFICADO', 'Inasistencia Justificada' 

    parvulo = models.ForeignKey(Parvulo, on_delete=models.CASCADE, related_name='asistencias')
    fecha = models.DateField(default=timezone.localdate)
    hora_ingreso = models.TimeField(null=True, blank=True)
    estado = models.CharField(max_length=15, choices=EstadosAsistencia.choices, default=EstadosAsistencia.AUSENTE)
    justificacion = models.TextField(blank=True, null=True)
    docente_responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.PROTECT, 
        null=True, 
        blank=True
    )
    # Período escolar al que pertenece el registro (multianualidad).
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='asistencias',
    )
    # Franja horaria: un párvulo puede tener un registro distinto por bloque.
    bloque = models.ForeignKey(
        BloqueAsistencia,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_bloque_actual_id,
        related_name='asistencias',
        verbose_name='Bloque horario',
    )
    # Sala congelada al registrar: la promoción no reescribe el histórico.
    sala = models.CharField(max_length=3, blank=True, verbose_name="Sala del registro")

    class Meta:
        unique_together = ('parvulo', 'fecha', 'bloque')
        verbose_name = "Registro de Asistencia"
        verbose_name_plural = "Registros de Asistencia"

    def __str__(self):
        return f"{self.parvulo.nombre} - {self.fecha} ({self.estado})"

    @property
    def sala_historica(self):
        """Sala congelada al registrar, con fallback para datos anteriores."""
        return etiqueta_sala(self.sala or self.parvulo.sala_id)


class LoteAsistencia(models.Model):
    """Marcaje masivo por sala/fecha/bloque; guarda el estado previo para deshacer."""

    fecha = models.DateField()
    sala = models.CharField(max_length=3, choices=Usuario.Salas.choices)
    bloque = models.ForeignKey(
        BloqueAsistencia,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_bloque_actual_id,
        related_name='lotes_asistencia',
        verbose_name='Bloque horario',
    )
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        related_name='lotes_asistencia',
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='lotes_asistencia'
    )
    creado = models.DateTimeField(auto_now_add=True)
    cambios = models.JSONField(default=list, verbose_name="Estado previo de cada párvulo")
    deshecho = models.BooleanField(default=False)
    deshecho_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='lotes_deshechos',
    )
    deshecho_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Lote de asistencia masiva"
        verbose_name_plural = "Lotes de asistencia masiva"
        ordering = ['-creado']

    def __str__(self):
        estado = 'deshecho' if self.deshecho else 'vigente'
        bloque = self.bloque.etiqueta if self.bloque_id else 'sin bloque'
        return f"Sala {self.sala} · {self.fecha} · {bloque} · {estado}"


def _hora_actual():
    """Devuelve la hora local actual para usar como valor por defecto."""
    return timezone.localtime().time()


# -----------------------------------------------------------------------------
# Novedades: observaciones pedagógicas, de alimentación, sueño, conducta o salud.
class Novedad(models.Model):
    """Registro diario de una observación o incidencia asociada a un párvulo."""

    class Categorias(models.TextChoices):
        ALIMENTACION = 'alimentacion', 'Alimentación'
        SUENO = 'sueno', 'Sueño / Descanso'
        CONDUCTA = 'conducta', 'Conducta / Pedagogía'
        SALUD = 'salud', 'Salud / Incidencia'
        OTRO = 'otro', 'Otro'

    parvulo = models.ForeignKey(
        Parvulo, on_delete=models.CASCADE, related_name='novedades'
    )
    categoria = models.CharField(max_length=20, choices=Categorias.choices)
    observaciones = models.TextField()
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='novedades_registradas',
    )
    fecha_hora = models.DateTimeField(auto_now_add=True)
    # Período escolar al que pertenece el registro (multianualidad).
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='novedades',
    )

    class Meta:
        verbose_name = "Novedad del párvulo"
        verbose_name_plural = "Novedades de los párvulos"
        ordering = ['-fecha_hora']

    def __str__(self):
        return (
            f"{self.get_categoria_display()} - {self.parvulo.nombre} "
            f"({self.fecha_hora.strftime('%d/%m/%Y %H:%M')})"
        )


# -----------------------------------------------------------------------------
# Observaciones personales: historial individual con hora, gravedad y sugerencia.
class ObservacionPersonalManager(models.Manager):
    """Permite consultar solo las anotaciones que siguen en la ficha."""

    def visibles(self):
        return self.exclude(estado=ObservacionPersonal.Estados.RETIRADA)


class ObservacionPersonal(models.Model):
    """Registro subjetivo del docente sobre un párvulo, con seguimiento histórico."""

    class Gravedades(models.TextChoices):
        BAJA = 'BAJA', 'Baja'
        MEDIA = 'MEDIA', 'Media'
        ALTA = 'ALTA', 'Alta'
        CRITICA = 'CRITICA', 'Crítica'

    class Estados(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente de acuse'
        ACUSADA = 'ACUSADA', 'Acusada por el titular'
        RETIRADA = 'RETIRADA', 'Retirada de la ficha'

    parvulo = models.ForeignKey(
        Parvulo, on_delete=models.CASCADE, related_name='observaciones_personales'
    )
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='observaciones_registradas',
    )
    fecha = models.DateField(default=timezone.localdate)
    hora = models.TimeField(default=_hora_actual)
    gravedad = models.CharField(max_length=10, choices=Gravedades.choices)
    descripcion = models.TextField(verbose_name="Descripción")
    sugerencia = models.TextField(blank=True, verbose_name="Sugerencia")
    creado = models.DateTimeField(auto_now_add=True)
    # Seguimiento del acuse del titular y baja lógica de la anotación.
    estado = models.CharField(max_length=10, choices=Estados.choices, default=Estados.PENDIENTE)
    acusada_por = models.ForeignKey(
        'apoderado.Apoderado',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='observaciones_acusadas',
    )
    acusada_en = models.DateTimeField(null=True, blank=True)
    retirada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='observaciones_retiradas',
    )
    retirada_en = models.DateTimeField(null=True, blank=True)
    motivo_retiro = models.TextField(blank=True, verbose_name="Motivo del retiro")
    # Período escolar al que pertenece el registro (multianualidad).
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='observaciones_personales',
    )
    # Sala congelada al registrar: la promoción no reescribe el histórico.
    sala = models.CharField(max_length=3, blank=True, verbose_name="Sala del registro")

    objects = ObservacionPersonalManager()

    class Meta:
        verbose_name = "Observación personal del párvulo"
        verbose_name_plural = "Historial de observaciones personales"
        ordering = ['-fecha', '-hora', '-creado']

    def __str__(self):
        return (
            f"{self.parvulo.nombre} · {self.get_gravedad_display()} "
            f"({self.fecha.strftime('%d/%m/%Y')} {self.hora.strftime('%H:%M')})"
        )

    @property
    def sala_historica(self):
        """Sala congelada al registrar, con fallback para datos anteriores."""
        return etiqueta_sala(self.sala or self.parvulo.sala_id)


# -----------------------------------------------------------------------------
# Información importante: antecedentes enviados por el apoderado titular.
class InformacionImportante(models.Model):
    """Dato relevante del titular que el docente consulta en la ficha del párvulo."""

    parvulo = models.ForeignKey(
        Parvulo, on_delete=models.CASCADE, related_name='informaciones_importantes'
    )
    registrado_por = models.ForeignKey(
        'apoderado.Apoderado',
        on_delete=models.PROTECT,
        related_name='informaciones_enviadas',
    )
    fecha = models.DateField(default=timezone.localdate)
    hora = models.TimeField(default=_hora_actual)
    asunto = models.CharField(max_length=120, verbose_name="Asunto")
    descripcion = models.TextField(verbose_name="Descripción")
    creado = models.DateTimeField(auto_now_add=True)
    # Período escolar al que pertenece el registro (multianualidad).
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='informaciones_importantes',
    )

    class Meta:
        verbose_name = "Información importante del apoderado"
        verbose_name_plural = "Informaciones importantes de los apoderados"
        ordering = ['-fecha', '-hora', '-creado']

    def __str__(self):
        return (
            f"{self.parvulo.nombre} · {self.asunto} "
            f"({self.fecha.strftime('%d/%m/%Y')} {self.hora.strftime('%H:%M')})"
        )