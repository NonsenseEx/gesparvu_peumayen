import hashlib
import hmac

from django.db import models
from django.conf import settings

from administrador.models import etiqueta_sala, get_default_periodo_id


class Retiro(models.Model):
    class Metodos(models.TextChoices):
        QR = 'QR', 'Escaneo de Código QR'
        MANUAL_RUT = 'MANUAL_RUT', 'Validación Manual por RUN'

    parvulo = models.ForeignKey('docente.Parvulo', on_delete=models.PROTECT, related_name='historial_retiros')
    retirado_por = models.ForeignKey('apoderado.Apoderado', on_delete=models.PROTECT, related_name='retiros_efectuados')
    recepcionista = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='retiros_validados')
    fecha_hora = models.DateTimeField(auto_now_add=True)
    metodo_validacion = models.CharField(max_length=15, choices=Metodos.choices, default=Metodos.QR)
    firma_digital = models.ImageField(upload_to='firmas/%Y/%m/', help_text="Captura en imagen de la firma")
    hash_firma = models.CharField(max_length=64, blank=True, null=True, help_text="SHA-256 de la firma")
    # Período escolar al que pertenece el retiro (multianualidad).
    periodo = models.ForeignKey(
        'administrador.PeriodoEscolar',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        default=get_default_periodo_id,
        related_name='retiros',
    )
    # Sala congelada al retirar: la promoción no reescribe el histórico.
    sala = models.CharField(max_length=3, blank=True, verbose_name="Sala del registro")

    class Meta:
        verbose_name = "Registro de Retiro"
        verbose_name_plural = "Registros de Retiro"

    def __str__(self):
        return f"Retiro: {self.parvulo.nombre} por {self.retirado_por.nombres} ({self.fecha_hora.strftime('%d/%m/%Y %H:%M')})"

    @property
    def sala_historica(self):
        """Sala congelada al retirar, con fallback para datos anteriores."""
        return etiqueta_sala(self.sala or self.parvulo.sala_id)

    def verificar_integridad_firma(self):
        """Recalcula el SHA-256 de la firma y lo compara en tiempo constante."""
        if not self.firma_digital or not self.hash_firma:
            return False
        try:
            contenido = self.firma_digital.read()
        except (OSError, ValueError):
            return False
        hash_calculado = hashlib.sha256(contenido).hexdigest()
        return hmac.compare_digest(hash_calculado, self.hash_firma)