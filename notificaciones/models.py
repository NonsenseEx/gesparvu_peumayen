from django.conf import settings
from django.db import models

from administrador.models import get_default_periodo_id


class Mensaje(models.Model):
    """Mensaje efímero de la mensajería interna: privado o aviso global."""

    class Tipos(models.TextChoices):
        PRIVADO = 'PRIVADO', 'Privado'
        GLOBAL = 'GLOBAL', 'Aviso global'

    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='mensajes_chat'
    )
    # Dueño de la conversación; en un aviso global queda en None.
    destinatario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='mensajes_recibidos',
    )
    tipo = models.CharField(
        max_length=10,
        choices=Tipos.choices,
        default=Tipos.PRIVADO,
    )
    # Clave de sala: 'privado_<id>' o 'global' (antes, la sala compartida).
    sala = models.CharField(max_length=50, default='docente', db_index=True)
    contenido = models.TextField()
    fecha_hora = models.DateTimeField(auto_now_add=True, db_index=True)
    # Período escolar al que pertenece el mensaje (multianualidad).
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='mensajes_chat',
    )

    class Meta:
        ordering = ['fecha_hora']
        verbose_name = "Mensaje de Chat"
        verbose_name_plural = "Mensajes de Chat"

    def __str__(self):
        return f"{self.autor}: {self.contenido[:50]}"
