from django.db import models
from django.contrib.auth.models import AbstractUser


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
            """Devuelve el nivel asignado a una sala (1 a 10)."""
            return NIVELES_POR_SALA.get(str(sala))

    rut = models.CharField(max_length=12, unique=True, verbose_name="RUN")
    telefono = models.CharField(max_length=15, blank=True, null=True)
    rol = models.CharField(max_length=15, choices=Roles.choices, default=Roles.RECEPCION)
    sala_nivel = models.CharField(
        max_length=20,
        choices=NivelesSala.choices,
        blank=True,
        verbose_name="Nivel / Sala",
        help_text="Nivel/sala asignado (solo docentes)",
    )
    sala = models.CharField(
        max_length=2,
        choices=Salas.choices,
        blank=True,
        verbose_name="Sala asignada",
        help_text="Sala 1 a 10 (solo docentes; vacía permite elegir cualquier sala)",
    )

    def __str__(self):
        return f"{self.get_full_name()} ({self.get_rol_display()}) - {self.rut}"


class EmergenciaPISE(models.Model):
    class TiposEmergencia(models.TextChoices):
        SISMO = 'SISMO', 'Sismo / Terremoto'
        INCENDIO = 'INCENDIO', 'Incendio'
        FUGA_GAS = 'FUGA_GAS', 'Fuga de Gas'
        SIMULACRO = 'SIMULACRO', 'Simulacro Programado'

    activado_por = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name='emergencias_activadas')
    tipo_emergencia = models.CharField(max_length=20, choices=TiposEmergencia.choices)
    fecha_hora_inicio = models.DateTimeField(auto_now_add=True)
    aforo_al_evacuar = models.PositiveSmallIntegerField(help_text="Párvulos presentes en sala")
    finalizada = models.BooleanField(default=False)
    observaciones = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = "Emergencia PISE"
        verbose_name_plural = "Emergencias PISE"

    def __str__(self):
        return f"Alerta {self.tipo_emergencia} - {self.fecha_hora_inicio.strftime('%d/%m/%Y %H:%M')}"