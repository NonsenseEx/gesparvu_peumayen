"""Bandeja in-app de notificaciones para apoderados.

Este módulo es el único punto de escritura de `NotificacionApoderado`.
No envía correos ni push: respeta el acuerdo de notificaciones solo in-app.
"""
import uuid

from django.urls import reverse
from django.utils import timezone

from apoderado.models import NotificacionApoderado


def crear_notificacion(
    destinatario,
    tipo,
    titulo,
    mensaje,
    *,
    actor=None,
    parvulo=None,
    retiro=None,
    url='',
    clave=None,
    periodo=None,
):
    """Crea (o actualiza por clave) una notificación para el apoderado."""
    if destinatario is None:
        return None

    datos = {
        'destinatario': destinatario,
        'tipo': tipo,
        'titulo': titulo,
        'mensaje': mensaje,
        'actor': actor,
        'parvulo': parvulo,
        'retiro': retiro,
        'url': url or '',
    }
    if periodo is not None:
        datos['periodo'] = periodo

    if clave:
        notificacion, _ = NotificacionApoderado.objects.update_or_create(
            clave=clave,
            defaults=datos,
        )
        return notificacion

    datos['clave'] = uuid.uuid4().hex
    return NotificacionApoderado.objects.create(**datos)


def _nombre_parvulo(parvulo):
    if parvulo is None:
        return 'un párvulo'
    return f'{parvulo.nombre} {parvulo.apellido}'.strip()


def notificar_retiro(retiro, destinatario, sufijo='titular'):
    """Avisa del retiro al titular o al apoderado que lo retiró."""
    parvulo = getattr(retiro, 'parvulo', None)
    hora = timezone.localtime(retiro.fecha_hora).strftime('%H:%M')
    mensaje = f'Retiraron a {_nombre_parvulo(parvulo)} a las {hora}.'
    return crear_notificacion(
        destinatario,
        NotificacionApoderado.Tipos.RETIRO_REGISTRADO,
        'Retiro registrado',
        mensaje,
        actor=getattr(retiro, 'recepcionista', None),
        parvulo=parvulo,
        retiro=retiro,
        url=reverse('apoderado:historial_retiros'),
        clave=f'retiro:{retiro.pk}:{sufijo}',
        periodo=getattr(retiro, 'periodo', None),
    )


def notificar_cuenta_creada(destinatario, actor=None, foto_pendiente=False):
    """Avisa de una cuenta nueva creada por administración o importación."""
    crear_notificacion(
        destinatario,
        NotificacionApoderado.Tipos.CUENTA_CREADA,
        'Tu cuenta fue creada',
        'Ya puedes ingresar con tu RUN. Si no recibiste tu contraseña, '
        'solicítala a administración.',
        actor=actor,
        clave=f'cuenta-creada:{destinatario.pk}',
    )
    if foto_pendiente and not destinatario.foto:
        crear_notificacion(
            destinatario,
            NotificacionApoderado.Tipos.FOTO_PENDIENTE,
            'Falta tu foto de perfil',
            'Sube tu foto desde el portal para poder generar tu código QR de retiro.',
            actor=actor,
            url=reverse('apoderado:generar_qr'),
            clave=f'foto-pendiente:{destinatario.pk}',
        )


def notificar_perfil_actualizado(destinatario, actor=None):
    """Registra un cambio de perfil hecho por administración."""
    return crear_notificacion(
        destinatario,
        NotificacionApoderado.Tipos.PERFIL_ACTUALIZADO,
        'Actualizaron tus datos',
        'Administración actualizó los datos de tu perfil. '
        'Revísalos y avisa si algo no es correcto.',
        actor=actor,
    )


def notificar_ficha_actualizada(parvulo, destinatario, actor=None):
    """Registra un cambio en la ficha editable del párvulo."""
    if destinatario is None:
        return None
    return crear_notificacion(
        destinatario,
        NotificacionApoderado.Tipos.FICHA_ACTUALIZADA,
        'Ficha actualizada',
        f'La ficha de {_nombre_parvulo(parvulo)} fue actualizada.',
        actor=actor,
        parvulo=parvulo,
        url=reverse('apoderado:ficha_parvulo', args=[parvulo.pk]),
    )


def notificar_cambio_titular(parvulo, titular, actor=None, nuevo=False):
    """Avisa al titular nuevo o al que dejó de serlo."""
    tipo = (
        NotificacionApoderado.Tipos.TITULAR_ASIGNADO
        if nuevo
        else NotificacionApoderado.Tipos.TITULAR_CAMBIADO
    )
    titulo = 'Ahora eres el titular' if nuevo else 'Ya no eres el titular'
    mensaje = (
        f'Fuiste asignado como apoderado titular de {_nombre_parvulo(parvulo)}.'
        if nuevo
        else f'Ya no figuras como apoderado titular de {_nombre_parvulo(parvulo)}.'
    )
    return crear_notificacion(
        titular, tipo, titulo, mensaje, actor=actor, parvulo=parvulo
    )


def notificar_alta_autorizado(parvulo, titular, autorizado, fecha, actor=None):
    """Avisa al titular y al tercero autorizado de la nueva vigencia."""
    texto_fecha = fecha.strftime('%d/%m/%Y')
    crear_notificacion(
        titular,
        NotificacionApoderado.Tipos.AUTORIZADO_ALTA,
        'Autorizado para retiro',
        f'{autorizado} puede retirar a {_nombre_parvulo(parvulo)} '
        f'hasta el {texto_fecha}.',
        actor=actor,
        parvulo=parvulo,
        url=reverse('apoderado:autorizados_parvulo', args=[parvulo.pk]),
    )
    if autorizado.usuario_id:
        crear_notificacion(
            autorizado,
            NotificacionApoderado.Tipos.AUTORIZADO_ASIGNADO,
            'Te autorizaron para un retiro',
            f'Puedes retirar a {_nombre_parvulo(parvulo)} hasta el {texto_fecha}.',
            actor=actor,
            parvulo=parvulo,
        )


def notificar_revocacion_autorizado(parvulo, titular, autorizado, actor=None):
    """Avisa al titular y al autorizado cuando se revoca la autorización."""
    crear_notificacion(
        titular,
        NotificacionApoderado.Tipos.AUTORIZADO_REVOCACION,
        'Autorización revocada',
        f'{autorizado} ya no puede retirar a {_nombre_parvulo(parvulo)}.',
        actor=actor,
        parvulo=parvulo,
        url=reverse('apoderado:autorizados_parvulo', args=[parvulo.pk]),
    )
    if autorizado.usuario_id:
        crear_notificacion(
            autorizado,
            NotificacionApoderado.Tipos.AUTORIZADO_REVOCADO,
            'Revocaron tu autorización',
            f'Ya no puedes retirar a {_nombre_parvulo(parvulo)}.',
            actor=actor,
            parvulo=parvulo,
        )


def notificar_emergencia(emergencia, accion, destinatarios, actor=None):
    """Notifica in-app a los titulares con cuenta sobre una emergencia.

    ``accion`` es ``'inicio'`` o ``'fin'``. La notificación es genérica para
    evitar exponer detalles sensibles de otros párvulos.
    """
    hora = timezone.localtime(emergencia.fecha_hora_inicio).strftime('%H:%M')
    tipo = emergencia.get_tipo_emergencia_display()
    if accion == 'fin':
        titulo = 'Emergencia finalizada'
        mensaje = (
            f'La emergencia de tipo {tipo} fue finalizada. '
            'El establecimiento retoma sus actividades con normalidad.'
        )
    else:
        titulo = 'Emergencia declarada'
        mensaje = (
            f'Se declaró una emergencia de tipo {tipo} a las {hora}. '
            'El establecimiento está aplicando su protocolo de seguridad. '
            'Mantente atento a nuevas instrucciones.'
        )

    creadas = 0
    for destinatario in destinatarios:
        crear_notificacion(
            destinatario,
            NotificacionApoderado.Tipos.EMERGENCIA,
            titulo,
            mensaje,
            actor=actor,
            url=reverse('apoderado:notificaciones'),
            clave=f'emergencia:{emergencia.pk}:{accion}:{destinatario.pk}',
            periodo=emergencia.periodo,
        )
        creadas += 1
    return creadas
