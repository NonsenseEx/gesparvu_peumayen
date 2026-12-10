"""Adaptadores de envío para las comunicaciones de emergencia.

Hoy el sistema funciona en modo manual. Estos adaptadores dejan preparada la
integración con un proveedor externo sin exigir credenciales para operar.
"""
from django.conf import settings


class ProveedorBase:
    nombre = 'base'

    def enviar(self, comunicacion):
        """Devuelve ``(exito, referencia, error)``."""
        raise NotImplementedError


class ProveedorManual(ProveedorBase):
    """Sin envío automático: el administrador gestiona la comunicación."""

    nombre = 'manual'

    def enviar(self, comunicacion):
        return (
            False,
            '',
            'Sin proveedor automático configurado; la comunicación se gestiona manualmente.',
        )


class ProveedorNoImplementado(ProveedorBase):
    """Stub para proveedores que aún no tienen credenciales ni integración."""

    nombre = 'stub'

    def enviar(self, comunicacion):
        return (
            False,
            '',
            'El proveedor está configurado pero su integración aún no está implementada.',
        )


def obtener_proveedor():
    """Selecciona el proveedor según ``EMERGENCIA_PROVEEDOR``."""
    nombre = (getattr(settings, 'EMERGENCIA_PROVEEDOR', 'manual') or 'manual').strip().lower()
    if nombre in ('', 'manual'):
        return ProveedorManual()
    return ProveedorNoImplementado()
