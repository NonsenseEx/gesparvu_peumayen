"""Context processor global: período seleccionado y catálogo de períodos."""
from .models import periodo_activo as obtener_periodo_activo
from .periodos import periodos_para_selector, resolver_periodo


# -----------------------------------------------------------------------------
# Hace que el selector esté disponible en cualquier plantilla sin pasar contexto.
def periodo_context(request):
    """Expone el período actual, el activo y la lista completa a las plantillas."""
    activo = obtener_periodo_activo()
    return {
        'periodo_actual': resolver_periodo(request),
        'periodo_activo': activo,
        'periodos_disponibles': periodos_para_selector(),
    }
