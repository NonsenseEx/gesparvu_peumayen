"""Context processor global: período seleccionado, catálogo y flags de la app."""
from django.conf import settings

from .models import periodo_activo as obtener_periodo_activo
from .periodos import puede_elegir_periodo, periodos_para_selector, resolver_periodo


# -----------------------------------------------------------------------------
# Hace que el selector esté disponible en cualquier plantilla sin pasar contexto.
def periodo_context(request):
    """Expone el período actual, el activo, la lista completa y flags de la app."""
    activo = obtener_periodo_activo()
    return {
        'periodo_actual': resolver_periodo(request),
        'periodo_activo': activo,
        # Solo administración puede revisar otros semestres.
        'periodos_disponibles': (
            periodos_para_selector()
            if puede_elegir_periodo(request.user)
            else []
        ),
        # La interfaz de 2FA solo se muestra si el interruptor está encendido.
        'dos_factores_habilitado': settings.HABILITAR_2FA,
    }
