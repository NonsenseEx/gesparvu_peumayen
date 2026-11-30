"""Etiquetas de plantilla para el portal del apoderado."""
from django import template

register = template.Library()


# -----------------------------------------------------------------------------
# Bandeja: cuenta las notificaciones sin leer para mostrarlas en el menú.
@register.simple_tag
def avisos_sin_leer(user):
    """Devuelve la cantidad de notificaciones in-app sin leer del apoderado."""
    if not user or not getattr(user, 'is_authenticated', False):
        return 0
    perfil = getattr(user, 'perfil_apoderado', None)
    if perfil is None:
        return 0
    return perfil.notificaciones.filter(leido=False).count()
