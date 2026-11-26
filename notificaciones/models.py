from django.conf import settings
from django.db import models

from administrador.models import get_default_periodo_id


class Mensaje(models.Model):
    """Mensaje del chat compartido entre administración, recepción y docentes."""

    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='mensajes_chat'
    )
    sala = models.CharField(max_length=50, default='docente')
    contenido = models.TextField()
    fecha_hora = models.DateTimeField(auto_now_add=True)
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
