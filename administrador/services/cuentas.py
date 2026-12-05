"""Estados de cuenta: suspensión temporal, desactivación y reactivación.

`is_active` sigue siendo la única fuente de verdad para el login. El tipo de
baja solo explica por qué la cuenta está inactiva y permite separar las
suspensiones temporales de las desactivaciones definitivas.
"""
from django.db import transaction
from django.utils import timezone

from ..models import EventoAuditoria, Usuario


class CuentaNoGestionable(ValueError):
    """El cambio de estado solicitado no está permitido."""


def _detalle(usuario, extra):
    base = f'cuenta: {usuario.get_full_name() or usuario.username} ({usuario.rut})'
    return f'{base} · {extra}' if extra else base


def _validar_cambio(actor, usuario):
    if actor is None:
        raise CuentaNoGestionable('No hay un administrador responsable del cambio.')
    if actor.pk == usuario.pk:
        raise CuentaNoGestionable('No puedes cambiar el estado de tu propia cuenta.')


def _es_ultimo_admin_activo(usuario):
    return (
        usuario.rol == Usuario.Roles.ADMINISTRADOR
        and usuario.is_active
        and not Usuario.objects.filter(
            rol=Usuario.Roles.ADMINISTRADOR, is_active=True
        ).exclude(pk=usuario.pk).exists()
    )


def _bloquear(usuario):
    """Relee la cuenta con bloqueo para evitar carreras entre administradores."""
    return Usuario.objects.select_for_update().get(pk=usuario.pk)


@transaction.atomic
def suspender(usuario, actor, motivo='', reactivacion_prevista=None):
    """Deja la cuenta inactiva por un tiempo, conservando todo su historial."""
    usuario = _bloquear(usuario)
    _validar_cambio(actor, usuario)
    if not usuario.is_active:
        raise CuentaNoGestionable('La cuenta ya está dada de baja.')
    if _es_ultimo_admin_activo(usuario):
        raise CuentaNoGestionable(
            'No puedes suspender al último administrador activo del sistema.'
        )

    usuario.is_active = False
    usuario.tipo_baja = Usuario.TiposBaja.SUSPENSION
    usuario.motivo_baja = (motivo or '').strip()
    usuario.baja_en = timezone.now()
    usuario.baja_por = actor
    usuario.reactivacion_prevista = reactivacion_prevista
    usuario.save(update_fields=[
        'is_active', 'tipo_baja', 'motivo_baja', 'baja_en',
        'baja_por', 'reactivacion_prevista',
    ])

    detalle = 'suspendida'
    if reactivacion_prevista:
        detalle = f'suspendida hasta {reactivacion_prevista:%d/%m/%Y}'
    if usuario.motivo_baja:
        detalle = f'{detalle} · motivo: {usuario.motivo_baja}'
    EventoAuditoria.objects.create(
        usuario=actor,
        accion=EventoAuditoria.Acciones.SUSPENSION_CUENTA,
        detalle=_detalle(usuario, detalle),
    )
    return usuario


@transaction.atomic
def desactivar(usuario, actor, motivo=''):
    """Deja la cuenta inactiva de forma indefinida, sin borrar historial."""
    usuario = _bloquear(usuario)
    _validar_cambio(actor, usuario)
    if not usuario.is_active and usuario.tipo_baja == Usuario.TiposBaja.DESACTIVACION:
        raise CuentaNoGestionable('La cuenta ya está desactivada.')
    if _es_ultimo_admin_activo(usuario):
        raise CuentaNoGestionable(
            'No puedes desactivar al último administrador activo del sistema.'
        )

    usuario.is_active = False
    usuario.tipo_baja = Usuario.TiposBaja.DESACTIVACION
    usuario.motivo_baja = (motivo or '').strip() or usuario.motivo_baja
    usuario.baja_en = timezone.now()
    usuario.baja_por = actor
    usuario.reactivacion_prevista = None
    usuario.save(update_fields=[
        'is_active', 'tipo_baja', 'motivo_baja', 'baja_en',
        'baja_por', 'reactivacion_prevista',
    ])

    detalle = 'desactivada'
    if usuario.motivo_baja:
        detalle = f'{detalle} · motivo: {usuario.motivo_baja}'
    EventoAuditoria.objects.create(
        usuario=actor,
        accion=EventoAuditoria.Acciones.DESACTIVACION_CUENTA,
        detalle=_detalle(usuario, detalle),
    )
    return usuario


@transaction.atomic
def reactivar(usuario, actor, detalle_extra=''):
    """Devuelve el acceso a una cuenta suspendida o desactivada."""
    usuario = _bloquear(usuario)
    _validar_cambio(actor, usuario)
    if usuario.is_active:
        raise CuentaNoGestionable('La cuenta ya estaba activa.')

    anterior = usuario.estado_cuenta_display
    if usuario.motivo_baja:
        anterior = f'{anterior}: {usuario.motivo_baja}'
    usuario.is_active = True
    usuario.tipo_baja = ''
    usuario.baja_en = None
    usuario.baja_por = None
    usuario.reactivacion_prevista = None
    # El motivo se conserva como referencia de la última baja; la auditoría
    # guarda el histórico completo de cada cambio.
    usuario.save(update_fields=[
        'is_active', 'tipo_baja', 'baja_en', 'baja_por',
        'reactivacion_prevista',
    ])

    detalle = f'reactivada (antes: {anterior})'
    if detalle_extra:
        detalle = f'{detalle} · {detalle_extra}'
    EventoAuditoria.objects.create(
        usuario=actor,
        accion=EventoAuditoria.Acciones.REACTIVACION_CUENTA,
        detalle=_detalle(usuario, detalle),
    )
    return usuario


def actualizar_motivo(usuario, motivo):
    """Actualiza la nota interna de una cuenta dada de baja."""
    if usuario.is_active:
        raise CuentaNoGestionable('Solo las cuentas dadas de baja tienen motivo.')
    usuario.motivo_baja = (motivo or '').strip()
    usuario.save(update_fields=['motivo_baja'])
    return usuario


def _ids(ids):
    limpios = []
    for valor in ids:
        try:
            numero = int(valor)
        except (TypeError, ValueError):
            continue
        if numero not in limpios:
            limpios.append(numero)
    return limpios


def reactivar_muchos(ids, actor):
    """Reactiva las cuentas seleccionadas; devuelve (ok, omitidas)."""
    aplicadas, omitidas = [], []
    for usuario in Usuario.objects.filter(pk__in=_ids(ids), is_active=False):
        try:
            aplicadas.append(reactivar(usuario, actor, 'reactivación masiva'))
        except CuentaNoGestionable as error:
            omitidas.append((usuario, str(error)))
    return aplicadas, omitidas


def desactivar_muchos(ids, actor, motivo=''):
    """Desactiva las cuentas suspendidas seleccionadas."""
    aplicadas, omitidas = [], []
    consulta = Usuario.objects.filter(
        pk__in=_ids(ids), is_active=False,
    ).exclude(tipo_baja=Usuario.TiposBaja.DESACTIVACION)
    for usuario in consulta:
        try:
            aplicadas.append(desactivar(usuario, actor, motivo))
        except CuentaNoGestionable as error:
            omitidas.append((usuario, str(error)))
    return aplicadas, omitidas
