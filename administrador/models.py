from django.core.exceptions import ValidationError
from django.db import models
from django.contrib.auth.models import AbstractUser, UserManager
from django.utils import timezone
from administrador.validators import validar_imagen_perfil


# -----------------------------------------------------------------------------
# Multianualidad: 2026 y 2027, dos semestres por año escolar.
class PeriodoEscolar(models.Model):
    """Período escolar (año + semestre) usado para separar los datos históricos."""

    class Semestres(models.IntegerChoices):
        PRIMERO = 1, '1° semestre'
        SEGUNDO = 2, '2° semestre'

    anio = models.PositiveSmallIntegerField(verbose_name="Año")
    semestre = models.PositiveSmallIntegerField(
        choices=Semestres.choices, verbose_name="Semestre"
    )
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    activo = models.BooleanField(default=False, verbose_name="Período activo")

    class Meta:
        verbose_name = "Período escolar"
        verbose_name_plural = "Períodos escolares"
        ordering = ['-anio', '-semestre']
        constraints = [
            models.UniqueConstraint(
                fields=['anio', 'semestre'], name='unique_anio_semestre'
            )
        ]

    @property
    def etiqueta(self):
        """Etiqueta legible del período, por ejemplo '2026 · 2° semestre'."""
        return f'{self.anio} · {self.get_semestre_display()}'

    def clean(self):
        """Valida fechas, solapes y que no exista más de un período activo."""
        super().clean()
        if self.fecha_inicio and self.fecha_fin:
            if self.fecha_inicio > self.fecha_fin:
                raise ValidationError({
                    'fecha_fin': 'La fecha de término debe ser posterior al inicio.'
                })
            solapes = PeriodoEscolar.objects.filter(
                fecha_inicio__lte=self.fecha_fin,
                fecha_fin__gte=self.fecha_inicio,
            )
            if self.pk:
                solapes = solapes.exclude(pk=self.pk)
            if solapes.exists():
                raise ValidationError(
                    'Las fechas se traslapan con otro período escolar.'
                )
        if self.activo:
            otros_activos = PeriodoEscolar.objects.filter(activo=True)
            if self.pk:
                otros_activos = otros_activos.exclude(pk=self.pk)
            if otros_activos.exists():
                raise ValidationError(
                    'Ya existe un período activo. Usa la acción "Activar período".'
                )

    def __str__(self):
        return self.etiqueta


def periodo_activo():
    """Devuelve el período marcado como activo o, si no hay, el más reciente."""
    periodo = PeriodoEscolar.objects.filter(activo=True).order_by('-anio', '-semestre').first()
    if periodo is None:
        periodo = PeriodoEscolar.objects.order_by('-anio', '-semestre').first()
    return periodo


def get_default_periodo_id():
    """Valor por defecto para las claves foráneas a PeriodoEscolar."""
    periodo = periodo_activo()
    return periodo.pk if periodo else None


# Nivel por defecto de cada sala (orden: 1-2 Sala Cuna, 3-6 Nivel Medio, 7-10 Transición).
NIVELES_POR_SALA = {
    '1': 'SALA_CUNA',
    '2': 'SALA_CUNA',
    '3': 'NIVEL_MEDIO',
    '4': 'NIVEL_MEDIO',
    '5': 'NIVEL_MEDIO',
    '6': 'NIVEL_MEDIO',
    '7': 'TRANSICION',
    '8': 'TRANSICION',
    '9': 'TRANSICION',
    '10': 'TRANSICION',
}


NACIONALIDADES = [
    ('CHILENA', 'Chilena'),
    ('VENEZOLANA', 'Venezolana'),
    ('HAITIANA', 'Haitiana'),
    ('COLOMBIANA', 'Colombiana'),
    ('PERUANA', 'Peruana'),
    ('BOLIVIANA', 'Boliviana'),
    ('ARGENTINA', 'Argentina'),
    ('ECUATORIANA', 'Ecuatoriana'),
    ('BRASILENA', 'Brasileña'),
    ('OTRA', 'Otra'),
    ('NO_INFORMADA', 'No informada'),
]

NACIONALIDAD_DEFAULT = 'NO_INFORMADA'
_NACIONALIDAD_LABELS = {codigo: etiqueta for codigo, etiqueta in NACIONALIDADES}
_NACIONALIDAD_NORMALIZADA = {
    etiqueta.strip().lower(): codigo for codigo, etiqueta in NACIONALIDADES
}
_NACIONALIDAD_NORMALIZADA.update({
    'brasilena': 'BRASILENA',
    'no informado': 'NO_INFORMADA',
    'no informada': 'NO_INFORMADA',
    '': 'NO_INFORMADA',
})


def normalizar_nacionalidad(valor):
    """Convierte texto/código a un código válido del catálogo."""
    texto = str(valor or '').strip()
    if not texto:
        return NACIONALIDAD_DEFAULT
    if texto in _NACIONALIDAD_LABELS:
        return texto
    return _NACIONALIDAD_NORMALIZADA.get(texto.lower(), 'OTRA' if texto else NACIONALIDAD_DEFAULT)


def etiqueta_nacionalidad(valor):
    codigo = normalizar_nacionalidad(valor) if valor not in _NACIONALIDAD_LABELS else valor
    return _NACIONALIDAD_LABELS.get(codigo, _NACIONALIDAD_LABELS[NACIONALIDAD_DEFAULT])


class UsuarioManager(UserManager):
    """Manager de Usuario con atajos para cuentas vigentes y eliminadas."""

    def visibles(self):
        """Cuentas que aún conservan su identidad (no anonimizadas)."""
        return self.filter(eliminada_en__isnull=True)

    def eliminadas(self):
        """Cuentas anonimizadas por eliminación definitiva."""
        return self.filter(eliminada_en__isnull=False)


class Usuario(AbstractUser):
    class Roles(models.TextChoices):
        ADMINISTRADOR = 'ADMIN', 'Administrador'
        DOCENTE = 'DOCENTE', 'Docente / Educadora'
        RECEPCION = 'RECEPCION', 'Personal de Recepción'
        APODERADO = 'APODERADO', 'Apoderado / Autorizado'

    class NivelesSala(models.TextChoices):
        SALA_CUNA = 'SALA_CUNA', 'Sala Cuna'
        NIVEL_MEDIO = 'NIVEL_MEDIO', 'Nivel Medio'
        TRANSICION = 'TRANSICION', 'Transición'

    class TiposBaja(models.TextChoices):
        """Motivo por el que una cuenta dejó de estar activa."""

        SUSPENSION = 'SUSPENSION', 'Suspensión temporal'
        DESACTIVACION = 'DESACTIVACION', 'Desactivación definitiva'
        ELIMINACION = 'ELIMINACION', 'Eliminación de cuenta'

    class Salas(models.TextChoices):
        """Las 10 salas ordenadas y su nivel por defecto."""
        SALA_1 = '1', 'Sala 1 · Sala Cuna'
        SALA_2 = '2', 'Sala 2 · Sala Cuna'
        SALA_3 = '3', 'Sala 3 · Nivel Medio'
        SALA_4 = '4', 'Sala 4 · Nivel Medio'
        SALA_5 = '5', 'Sala 5 · Nivel Medio'
        SALA_6 = '6', 'Sala 6 · Nivel Medio'
        SALA_7 = '7', 'Sala 7 · Transición'
        SALA_8 = '8', 'Sala 8 · Transición'
        SALA_9 = '9', 'Sala 9 · Transición'
        SALA_10 = '10', 'Sala 10 · Transición'

        @classmethod
        def nivel_de(cls, sala):
            """Nivel vigente de la sala; usa el catálogo si aún no está en BD."""
            nivel = Sala.objects.filter(pk=str(sala)).values_list('nivel', flat=True).first()
            return nivel or NIVELES_POR_SALA.get(str(sala))

    rut = models.CharField(max_length=12, unique=True, verbose_name="RUN")
    telefono = models.CharField(max_length=15, blank=True, null=True)
    rol = models.CharField(max_length=15, choices=Roles.choices, default=Roles.RECEPCION)
    foto = models.ImageField(
        upload_to='usuarios/%Y/%m/',
        blank=True,
        null=True,
        verbose_name="Foto de perfil",
        validators=[validar_imagen_perfil],
        help_text="Foto de perfil para identificación interna (opcional).",
    )
    sala_nivel = models.CharField(
        max_length=20,
        choices=NivelesSala.choices,
        blank=True,
        verbose_name="Nivel / Sala",
        help_text="Nivel/sala asignado (solo docentes)",
    )
    sala = models.ForeignKey(
        'Sala',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='sala',
        related_name='docentes',
        verbose_name="Sala asignada",
        help_text="Sala asignada (solo docentes; vacía permite elegir cualquier sala)",
    )
    # Fecha de referencia de la verificación semestral. El valor por defecto da
    # un mes de gracia tanto a cuentas nuevas como a las existentes al migrar.
    ultima_confirmacion = models.DateTimeField(
        default=timezone.now,
        null=True,
        blank=True,
        verbose_name="Última confirmación de cuenta",
    )
    # Cuentas creadas por importación: la clave es temporal y debe cambiarse
    # en el primer ingreso para activar la cuenta.
    password_temporal = models.BooleanField(
        default=False,
        verbose_name="Contraseña temporal pendiente",
    )
    activacion_solicitada = models.BooleanField(
        default=False,
        verbose_name="Solicitó activación a administración",
    )
    # Estado de baja: is_active sigue siendo el interruptor real del login.
    tipo_baja = models.CharField(
        max_length=15,
        choices=TiposBaja.choices,
        blank=True,
        default='',
        verbose_name="Tipo de baja",
    )
    motivo_baja = models.TextField(blank=True, verbose_name="Motivo de la baja")
    baja_en = models.DateTimeField(
        null=True, blank=True, verbose_name="Fecha de baja"
    )
    baja_por = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='bajas_aplicadas',
        verbose_name="Baja aplicada por",
    )
    reactivacion_prevista = models.DateField(
        null=True, blank=True, verbose_name="Reactivación prevista"
    )
    # Eliminación definitiva: la fila se conserva para no romper el historial,
    # pero la identidad se anonimiza y la cuenta no puede volver a usarse.
    eliminada_en = models.DateTimeField(
        null=True, blank=True, db_index=True, verbose_name="Eliminada en"
    )
    eliminada_por = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='eliminaciones_aplicadas',
        verbose_name="Eliminada por",
    )
    motivo_eliminacion = models.TextField(
        blank=True, verbose_name="Motivo de la eliminación"
    )
    # SHA-256 del RUN original: permite detectar re-registros sin conservar el dato.
    rut_original_hash = models.CharField(
        max_length=64,
        blank=True,
        verbose_name="Hash del RUN original",
    )

    objects = UsuarioManager()

    def __str__(self):
        if self.esta_eliminada:
            return f'Cuenta eliminada #{self.pk} ({self.get_rol_display()})'
        return f"{self.get_full_name()} ({self.get_rol_display()}) - {self.rut}"

    @property
    def esta_eliminada(self):
        """La cuenta fue anonimizada por una eliminación definitiva."""
        return self.eliminada_en is not None

    @property
    def estado_cuenta(self):
        """Estado derivado: activa, suspendida, desactivada o eliminada."""
        if self.esta_eliminada:
            return self.TiposBaja.ELIMINACION
        if self.is_active:
            return 'ACTIVA'
        return self.tipo_baja or self.TiposBaja.DESACTIVACION

    @property
    def estado_cuenta_display(self):
        if self.esta_eliminada:
            return 'Eliminada'
        if self.is_active:
            return 'Activa'
        return self.get_tipo_baja_display() or 'Desactivada'

    @property
    def reactivacion_vencida(self):
        """True si la fecha prevista de reactivación ya pasó."""
        return bool(
            not self.is_active
            and self.tipo_baja == self.TiposBaja.SUSPENSION
            and self.reactivacion_prevista
            and self.reactivacion_prevista < timezone.localdate()
        )

    @property
    def get_sala_display(self):
        """Compatibilidad con plantillas que antes usaban el choices de texto."""
        return str(self.sala) if self.sala_id else ''

    @property
    def foto_perfil_url(self):
        """URL de foto real o filler estatico segun rol."""
        foto = getattr(self, "foto", None)
        if foto:
            name = getattr(foto, "name", "")
            if name:
                try:
                    return foto.url
                except Exception:
                    pass
        from django.templatetags.static import static
        fillers = {
            self.Roles.ADMINISTRADOR: "pfp_filler/admin.jpg",
            self.Roles.DOCENTE: "pfp_filler/docente.jpg",
            self.Roles.RECEPCION: "pfp_filler/recepcion.jpg",
            self.Roles.APODERADO: "pfp_filler/recepcion.jpg",
        }
        ruta = fillers.get(self.rol)
        return static(ruta) if ruta else static("pfp_filler/admin.jpg")


class Sala(models.Model):
    """Sala administrable: permite altas, cambios de nivel y baja lógica."""

    numero = models.CharField(max_length=3, primary_key=True, verbose_name="Número")
    nombre = models.CharField(max_length=80, verbose_name="Nombre")
    nivel = models.CharField(max_length=20, choices=Usuario.NivelesSala.choices)
    orden = models.PositiveSmallIntegerField(default=0)
    activa = models.BooleanField(default=True)
    capacidad = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        verbose_name = "Sala"
        verbose_name_plural = "Salas"
        ordering = ['orden', 'numero']

    def __str__(self):
        return str(self.nombre)


def salas_choices(solo_activas=False):
    """Opciones de salas para formularios y filtros, desde la base de datos."""
    consulta = Sala.objects.all()
    if solo_activas:
        consulta = consulta.filter(activa=True)
    return [(sala.pk, str(sala)) for sala in consulta]


def etiqueta_sala(valor):
    """Etiqueta legible de una sala guardada como snapshot."""
    if not valor:
        return ''
    return (
        Sala.objects.filter(pk=str(valor))
        .values_list('nombre', flat=True)
        .first()
        or str(valor)
    )


# -----------------------------------------------------------------------------
# Auditoría: registro inmutable de acciones sensibles (retiros, altas, ediciones).
class EventoAuditoria(models.Model):
    """Bitácora de acciones sensibles; solo se escribe desde el servidor."""

    class Acciones(models.TextChoices):
        LOGIN = 'LOGIN', 'Inicio de sesión'
        RETIRAR_QR = 'RETIRAR_QR', 'Retiro con QR'
        RETIRAR_MANUAL = 'RETIRAR_MANUAL', 'Retiro manual'
        EDITAR_FICHA = 'EDITAR_FICHA', 'Edición de ficha'
        ALTA_AUTORIZADO = 'ALTA_AUTORIZADO', 'Alta de autorizado'
        BAJA_AUTORIZADO = 'BAJA_AUTORIZADO', 'Baja de autorizado'
        QR_RECHAZADO = 'QR_RECHAZADO', 'QR rechazado'
        ASISTENCIA_MASIVA = 'ASISTENCIA_MASIVA', 'Asistencia masiva'
        DESHACER_ASISTENCIA = 'DESHACER_ASISTENCIA', 'Deshacer asistencia masiva'
        RETIRAR_ANOTACION = 'RETIRAR_ANOTACION', 'Retirar anotación de la ficha'
        RESTAURAR_ANOTACION = 'RESTAURAR_ANOTACION', 'Restaurar anotación en la ficha'
        ACUSAR_ANOTACION = 'ACUSAR_ANOTACION', 'Acuse de anotación por el titular'
        PROMOCION_PARVULOS = 'PROMOCION_PARVULOS', 'Promoción de párvulos entre salas'
        PASSWORD_RESET = 'PASSWORD_RESET', 'Recuperación de contraseña completada'
        DOS_FACTORES_ACTIVAR = '2FA_ACTIVAR', 'Activación de segundo factor'
        DOS_FACTORES_DESACTIVAR = '2FA_DESACTIVAR', 'Desactivación de segundo factor'
        DOS_FACTORES_FALLIDO = '2FA_FALLIDO', 'Verificación de segundo factor fallida'
        CUENTA_CONFIRMADA = 'CUENTA_CONFIRMADA', 'Cuenta confirmada'
        SUSPENSION_CUENTA = 'SUSPENSION_CUENTA', 'Suspensión de cuenta'
        DESACTIVACION_CUENTA = 'DESACTIVACION_CUENTA', 'Desactivación de cuenta'
        REACTIVACION_CUENTA = 'REACTIVACION_CUENTA', 'Reactivación de cuenta'
        CUENTA_ELIMINADA = 'CUENTA_ELIMINADA', 'Cuenta eliminada'
        EMERGENCIA_INICIO = 'EMERGENCIA_INICIO', 'Emergencia declarada'
        EMERGENCIA_FIN = 'EMERGENCIA_FIN', 'Emergencia finalizada'
        ASISTENCIA_BLOQUEO = 'ASISTENCIA_BLOQUEO', 'Asistencia bloqueada'
        ASISTENCIA_LIBERADA = 'ASISTENCIA_LIBERADA', 'Asistencia habilitada'
        CONTACTO_EMERGENCIA = 'CONTACTO_EMERGENCIA', 'Contacto de emergencia editado'
        COMUNICADO_PREP = 'COMUNICADO_PREP', 'Comunicado de emergencia preparado'

    usuario = models.ForeignKey(
        Usuario, on_delete=models.PROTECT, related_name='eventos_auditoria'
    )
    accion = models.CharField(max_length=20, choices=Acciones.choices)
    parvulo = models.ForeignKey(
        'docente.Parvulo',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='eventos_auditoria',
    )
    detalle = models.TextField(blank=True, verbose_name="Detalle")
    ip = models.GenericIPAddressField(null=True, blank=True, verbose_name="Dirección IP")
    fecha_hora = models.DateTimeField(auto_now_add=True)
    periodo = models.ForeignKey(
        PeriodoEscolar,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='eventos_auditoria',
    )

    class Meta:
        verbose_name = "Evento de auditoría"
        verbose_name_plural = "Eventos de auditoría"
        ordering = ['-fecha_hora']
        indexes = [models.Index(fields=['-fecha_hora', 'accion'])]

    def __str__(self):
        return (
            f'{self.get_accion_display()} · '
            f'{self.usuario.get_full_name() or self.usuario.username} · '
            f'{self.fecha_hora.strftime("%d/%m/%Y %H:%M")}'
        )


class ImportacionUsuarios(models.Model):
    """Carga masiva revisada por administración antes de aplicar cambios."""

    class Estados(models.TextChoices):
        PENDIENTE = 'PENDIENTE', 'Pendiente de confirmación'
        APLICADO = 'APLICADO', 'Aplicado'

    token = models.CharField(max_length=40, unique=True, db_index=True)
    administrador = models.ForeignKey(
        Usuario, on_delete=models.PROTECT, related_name='importaciones'
    )
    archivo_nombre = models.CharField(max_length=200)
    payload = models.JSONField(default=dict)
    estado = models.CharField(
        max_length=12, choices=Estados.choices, default=Estados.PENDIENTE
    )
    creado = models.DateTimeField(auto_now_add=True)
    resultado = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = "Importación de usuarios"
        verbose_name_plural = "Importaciones de usuarios"
        ordering = ['-creado']

    def __str__(self):
        return f'{self.archivo_nombre} · {self.get_estado_display()}'


class EmergenciaPISE(models.Model):
    class TiposEmergencia(models.TextChoices):
        SISMO = 'SISMO', 'Sismo / Terremoto'
        INCENDIO = 'INCENDIO', 'Incendio'
        FUGA_GAS = 'FUGA_GAS', 'Fuga de Gas'
        INUNDACION = 'INUNDACION', 'Inundación'
        VIOLENCIA = 'VIOLENCIA', 'Violencia / Alerta de seguridad'
        SIMULACRO = 'SIMULACRO', 'Simulacro Programado'
        OTRO = 'OTRO', 'Otra emergencia'

    class Alcances(models.TextChoices):
        ESTABLECIMIENTO = 'ESTABLECIMIENTO', 'Todo el establecimiento'
        SALA = 'SALA', 'Una sala'

    activado_por = models.ForeignKey(
        Usuario, on_delete=models.PROTECT, related_name='emergencias_activadas'
    )
    tipo_emergencia = models.CharField(
        max_length=20, choices=TiposEmergencia.choices
    )
    fecha_hora_inicio = models.DateTimeField(auto_now_add=True)
    aforo_al_evacuar = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Párvulos presentes al momento de declarar la emergencia",
    )
    finalizada = models.BooleanField(default=False)
    finalizada_en = models.DateTimeField(null=True, blank=True)
    finalizada_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='emergencias_finalizadas',
    )
    alcance = models.CharField(
        max_length=15,
        choices=Alcances.choices,
        default=Alcances.ESTABLECIMIENTO,
    )
    sala = models.ForeignKey(
        Sala,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='emergencias',
        help_text="Solo si el alcance es una sala.",
    )
    bloquea_asistencia = models.BooleanField(
        default=True,
        verbose_name="Bloquear asistencia mientras esté activa",
    )
    observaciones = models.TextField(blank=True, null=True)
    periodo = models.ForeignKey(
        PeriodoEscolar,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='emergencias',
    )

    class Meta:
        verbose_name = "Emergencia PISE"
        verbose_name_plural = "Emergencias PISE"
        ordering = ['-fecha_hora_inicio']

    def __str__(self):
        return (
            f"Alerta {self.get_tipo_emergencia_display()} - "
            f"{self.fecha_hora_inicio.strftime('%d/%m/%Y %H:%M')}"
        )

    @property
    def activa(self):
        return not self.finalizada

    @property
    def es_violenta(self):
        return self.tipo_emergencia == self.TiposEmergencia.VIOLENCIA


class BloqueoAsistencia(models.Model):
    """Bloqueo del marcaje de asistencia para una fecha completa."""

    class Motivos(models.TextChoices):
        EMERGENCIA = 'EMERGENCIA', 'Emergencia'
        CIERRE = 'CIERRE', 'Cierre del establecimiento'
        MANTENIMIENTO = 'MANTENIMIENTO', 'Mantenimiento'
        OTRO = 'OTRO', 'Otro motivo'

    fecha = models.DateField(
        unique=True,
        default=timezone.localdate,
        verbose_name="Fecha bloqueada",
    )
    motivo = models.CharField(
        max_length=15, choices=Motivos.choices, default=Motivos.EMERGENCIA
    )
    detalle = models.TextField(blank=True)
    emergencia = models.ForeignKey(
        EmergenciaPISE,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='bloqueos',
    )
    activo = models.BooleanField(default=True)
    levantado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='bloqueos_asistencia_levantados',
    )
    levantado_en = models.DateTimeField(null=True, blank=True)
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name='bloqueos_asistencia_creados',
    )
    creado = models.DateTimeField(auto_now_add=True)
    periodo = models.ForeignKey(
        PeriodoEscolar,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='bloqueos_asistencia',
    )

    class Meta:
        verbose_name = "Bloqueo de asistencia"
        verbose_name_plural = "Bloqueos de asistencia"
        ordering = ['-fecha']

    def __str__(self):
        estado = 'activo' if self.activo else 'levantado'
        return f"Bloqueo {self.fecha} · {self.get_motivo_display()} · {estado}"


class ContactoEmergenciaDirectorio(models.Model):
    """Directorio editable de contactos internos e institucionales."""

    class Tipos(models.TextChoices):
        INSTITUCIONAL = 'INSTITUCIONAL', 'Institucional'
        INTERNO = 'INTERNO', 'Contacto interno'
        OTRO = 'OTRO', 'Otro'

    tipo = models.CharField(
        max_length=15, choices=Tipos.choices, default=Tipos.INSTITUCIONAL
    )
    nombre = models.CharField(max_length=150)
    institucion = models.CharField(max_length=120, blank=True)
    cargo = models.CharField(max_length=100, blank=True)
    telefono = models.CharField(max_length=30)
    telefono_alternativo = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    direccion = models.CharField(max_length=200, blank=True)
    notas = models.TextField(blank=True)
    activo = models.BooleanField(default=True)
    orden = models.PositiveSmallIntegerField(default=0)
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name='contactos_emergencia_creados',
    )
    actualizado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='contactos_emergencia_actualizados',
    )
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Contacto del directorio de emergencia"
        verbose_name_plural = "Directorio de emergencia"
        ordering = ['orden', 'nombre']

    def __str__(self):
        institucion = f' · {self.institucion}' if self.institucion else ''
        return f'{self.nombre}{institucion} ({self.telefono})'


class ComunicacionEmergencia(models.Model):
    """Cola de comunicaciones de emergencia, preparada para un proveedor externo.

    Hoy funciona en modo manual: el administrador puede copiar el mensaje o
    abrir WhatsApp/llamada. Cuando se configure un proveedor, esta misma cola
    podrá procesarse sin cambiar la interfaz ni los datos.
    """

    class Canales(models.TextChoices):
        SMS = 'SMS', 'SMS'
        WHATSAPP = 'WHATSAPP', 'WhatsApp'
        LLAMADA = 'LLAMADA', 'Llamada'
        EMAIL = 'EMAIL', 'Correo electrónico'

    class Estados(models.TextChoices):
        BORRADOR = 'BORRADOR', 'Borrador'
        PENDIENTE = 'PENDIENTE', 'Pendiente'
        MANUAL = 'MANUAL', 'Gestión manual'
        ENVIADO = 'ENVIADO', 'Enviado'
        FALLIDO = 'FALLIDO', 'Fallido'
        CANCELADO = 'CANCELADO', 'Cancelado'

    emergencia = models.ForeignKey(
        EmergenciaPISE,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='comunicaciones',
    )
    parvulo = models.ForeignKey(
        'docente.Parvulo',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='comunicaciones_emergencia',
    )
    contacto = models.ForeignKey(
        ContactoEmergenciaDirectorio,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='comunicaciones',
    )
    destinatario_nombre = models.CharField(max_length=150)
    destinatario_telefono = models.CharField(max_length=30, blank=True)
    destinatario_email = models.EmailField(blank=True)
    canal = models.CharField(
        max_length=10, choices=Canales.choices, default=Canales.WHATSAPP
    )
    mensaje = models.TextField()
    estado = models.CharField(
        max_length=10, choices=Estados.choices, default=Estados.PENDIENTE
    )
    proveedor = models.CharField(max_length=40, blank=True)
    referencia_externa = models.CharField(max_length=120, blank=True)
    error = models.TextField(blank=True)
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name='comunicaciones_emergencia_creadas',
    )
    creado = models.DateTimeField(auto_now_add=True)
    enviado_en = models.DateTimeField(null=True, blank=True)
    periodo = models.ForeignKey(
        PeriodoEscolar,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='comunicaciones_emergencia',
    )

    class Meta:
        verbose_name = "Comunicación de emergencia"
        verbose_name_plural = "Comunicaciones de emergencia"
        ordering = ['-creado']

    def __str__(self):
        return f'{self.get_canal_display()} a {self.destinatario_nombre} ({self.get_estado_display()})'