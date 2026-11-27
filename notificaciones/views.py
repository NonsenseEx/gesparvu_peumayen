"""Vistas de mensajería interna: inbox admin, chats aislados y avisos globales."""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from administrador.mixins import rol_requerido
from administrador.models import Usuario, periodo_activo
from administrador.periodos import resolver_periodo, url_con_periodo

from .models import Mensaje
from .servicios import (
    CLAVES_PROHIBIDAS,
    limpiar_mensajes_viejos,
    mensajes_de_hoy,
    sala_privada,
    serializar,
    texto_valido,
)


# -----------------------------------------------------------------------------
# Utilidades: el inbox solo lista conversaciones del personal operativo.
def _conversaciones_activas():
    """Docentes y recepcionistas activos, con orden estable por rol y nombre."""
    return list(
        Usuario.objects.filter(
            is_active=True,
            rol__in=(Usuario.Roles.DOCENTE, Usuario.Roles.RECEPCION),
        ).order_by('rol', 'first_name', 'last_name', 'username')
    )


def _resumen_conversaciones(periodo=None):
    """Último mensaje del día por conversación para el inbox del administrador."""
    resumen = []
    for usuario in _conversaciones_activas():
        historial = mensajes_de_hoy(
            sala_privada(usuario.pk), periodo, limite=1, limpiar=False
        )
        resumen.append({
            'usuario': usuario,
            'sala': sala_privada(usuario.pk),
            'ultimo': historial[0] if historial else None,
        })
    return resumen


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def inbox_view(request):
    """Inbox del administrador con las conversaciones activas de la jornada."""
    periodo = resolver_periodo(request)
    conversaciones = _resumen_conversaciones(periodo)
    seleccion_id = request.GET.get('con', '').strip()
    seleccionado = next(
        (item for item in conversaciones if str(item['usuario'].pk) == seleccion_id),
        conversaciones[0] if conversaciones else None,
    )
    mensajes = (
        mensajes_de_hoy(seleccionado['sala'], periodo)
        if seleccionado else []
    )

    context = {
        'conversaciones': conversaciones,
        'seleccionado': seleccionado,
        'mensajes': mensajes,
        'avisos_globales': mensajes_de_hoy('global', periodo, limite=10),
        'periodo_seleccionado': periodo,
    }
    return render(request, 'notificaciones/inbox.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def chat_estado_view(request):
    """Estado ligero del inbox para polling: último mensaje por conversación."""
    periodo = resolver_periodo(request)
    estado = {}
    for item in _resumen_conversaciones(periodo):
        ultimo = item['ultimo']
        estado[str(item['usuario'].pk)] = {
            'autor': ultimo.autor.get_full_name() or ultimo.autor.username if ultimo else '',
            'contenido': ultimo.contenido if ultimo else '',
            'hora': (
                ultimo.fecha_hora.astimezone().strftime('%H:%M') if ultimo else ''
            ),
        }
    return JsonResponse({
        'conversaciones': estado,
        'globales': len(mensajes_de_hoy('global', periodo, limite=50)),
    })


@rol_requerido(Usuario.Roles.ADMINISTRADOR, Usuario.Roles.DOCENTE, Usuario.Roles.RECEPCION)
def chat_privado_view(request):
    """Chat aislado del usuario con administración; el admin elige la conversación."""
    es_admin = (
        request.user.is_superuser
        or request.user.rol == Usuario.Roles.ADMINISTRADOR
    )
    if es_admin:
        usuario_id = request.GET.get('con', '').strip()
        if not usuario_id.isdigit():
            return redirect('administrador:chat')
    else:
        usuario_id = str(request.user.pk)

    destinatario = get_object_or_404(Usuario, pk=int(usuario_id), is_active=True)
    roles_chat = (Usuario.Roles.DOCENTE, Usuario.Roles.RECEPCION)
    if es_admin:
        if destinatario.rol not in roles_chat:
            return redirect('administrador:chat')
    elif request.user.rol not in roles_chat:
        raise PermissionDenied('Este chat es solo para docentes y recepción.')

    periodo = resolver_periodo(request)
    sala = sala_privada(destinatario.pk)
    context = {
        'destinatario': destinatario,
        'sala': sala,
        'mensajes': mensajes_de_hoy(sala, periodo),
        'periodo_seleccionado': periodo,
        'es_admin': es_admin,
    }
    return render(request, 'notificaciones/chat_privado.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def aviso_global_view(request):
    """Publica un aviso de emergencia para todo el personal operativo activo."""
    texto = texto_valido(request.POST.get('mensaje'))
    periodo = resolver_periodo(request)
    destino = url_con_periodo(reverse('administrador:chat'), periodo)

    # Un aviso es solo texto: cualquier clave de adjunto invalida el envío.
    if CLAVES_PROHIBIDAS.intersection(request.POST):
        texto = ''

    if not texto:
        messages.error(request, 'Escribe un aviso de hasta 1000 caracteres.')
        return redirect(destino)

    aviso = Mensaje.objects.create(
        autor=request.user,
        destinatario=None,
        tipo=Mensaje.Tipos.GLOBAL,
        sala='global',
        contenido=texto,
        periodo=periodo_activo(),
    )
    canal = get_channel_layer()
    if canal is not None:
        async_to_sync(canal.group_send)(
            'chat_global',
            {
                'type': 'chat_message',
                'mensaje': serializar(aviso, request.user),
            },
        )
    messages.success(request, 'Aviso global enviado al personal activo.')
    return redirect(destino)


def _limpieza_al_entrar(view):
    """Envuelve una vista para limpiar mensajes de jornadas anteriores."""
    def envuelta(request, *args, **kwargs):
        limpiar_mensajes_viejos()
        return view(request, *args, **kwargs)
    return envuelta


inbox_view = _limpieza_al_entrar(inbox_view)
chat_estado_view = _limpieza_al_entrar(chat_estado_view)
chat_privado_view = _limpieza_al_entrar(chat_privado_view)
