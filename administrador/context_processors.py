"""Context processor global: período seleccionado y catálogo de períodos."""
from .models import Usuario, periodo_activo as obtener_periodo_activo
from .periodos import periodos_para_selector, resolver_periodo


# -----------------------------------------------------------------------------
# Hace que el selector esté disponible en cualquier plantilla sin pasar contexto.
def periodo_context(request):
    """Expone el período actual, el activo y la lista completa a las plantillas."""
    activo = obtener_periodo_activo()
    usuario = request.user
    es_docente = (
        getattr(usuario, 'is_authenticated', False)
        and not usuario.is_superuser
        and usuario.rol == Usuario.Roles.DOCENTE
    )
    return {
        'periodo_actual': resolver_periodo(request),
        'periodo_activo': activo,
        # El docente trabaja siempre en el vigente: no se ofrece el selector.
        'periodos_disponibles': [] if es_docente else periodos_para_selector(),
    }
