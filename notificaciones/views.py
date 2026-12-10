"""Vistas de mensajería interna: inbox admin, chats aislados y avisos globales."""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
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
    sala_de_conversacion,
    sala_privada,
    serializar,
    texto_valido,
)


ROLES_CONVERSACION = (
    Usuario.Roles.ADMINISTRADOR,
    Usuario.Roles.DOCENTE,
    Usuario.Roles.RECEPCION,
)
ROLES_FILTRO = (
    (Usuario.Roles.DOCENTE, 'Docentes'),
    (Usuario.Roles.RECEPCION, 'Recepción'),
    (Usuario.Roles.ADMINISTRADOR, 'Administradores'),
)


# -----------------------------------------------------------------------------
# Utilidades: el inbox lista al personal operativo y a los demás administradores.
def _conversaciones_visibles(usuario_actual, rol='', q=''):
    """Contactos con los que el administrador puede conversar, ya filtrados."""
    consulta = Usuario.objects.filter(is_active=True, rol__in=ROLES_CONVERSACION)
    if usuario_actual.rol == Usuario.Roles.ADMINISTRADOR:
        consulta = consulta.exclude(pk=usuario_actual.pk)
    if rol in {opcion for opcion, _ in ROLES_FILTRO}:
        consulta = consulta.filter(rol=rol)
    q = (q or '').strip()
    if q:
        consulta = consulta.filter(
            Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(username__icontains=q)
            | Q(rut__icontains=q)
        )
    return list(
        consulta.order_by('rol', 'first_name', 'last_name', 'username')
    )


def _item_conversacion(usuario_actual, usuario, periodo=None):
    """Arma la fila del inbox con la última intervención de la jornada."""
    sala = sala_de_conversacion(usuario_actual, usuario)
    historial = mensajes_de_hoy(sala, periodo, limite=1, limpiar=False)
    return {
        'usuario': usuario,
        'sala': sala,
        'ultimo': historial[0] if historial else None,
    }


def _resumen_conversaciones(usuario_actual, periodo=None, rol='', q=''):
    """Último mensaje del día por conversación para el inbox del administrador."""
    return [
        _item_conversacion(usuario_actual, usuario, periodo)
        for usuario in _conversaciones_visibles(usuario_actual, rol, q)
    ]


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def inbox_view(request):
    """Inbox del administrador con las conversaciones activas de la jornada."""
    periodo = resolver_periodo(request)
    q = (request.GET.get('q') or '').strip()
    rol_filtro = (request.GET.get('rol') or '').strip()
    if rol_filtro not in {opcion for opcion, _ in ROLES_FILTRO}:
        rol_filtro = ''

    conversaciones = _resumen_conversaciones(
        request.user, periodo, rol_filtro, q
    )
    seleccion_id = request.GET.get('con', '').strip()
    seleccionado = next(
        (item for item in conversaciones if str(item['usuario'].pk) == seleccion_id),
        None,
    )
    # Si el filtro oculta la conversación abierta, se conserva igualmente para
    # que el panel de mensajes no desaparezca mientras se busca.
    if seleccionado is None and seleccion_id.isdigit():
        usuario = (
            Usuario.objects.filter(
                pk=int(seleccion_id),
                is_active=True,
                rol__in=ROLES_CONVERSACION,
            )
            .exclude(pk=request.user.pk)
            .first()
        )
        if usuario is not None:
            seleccionado = _item_conversacion(request.user, usuario, periodo)
    if seleccionado is None and conversaciones:
        seleccionado = conversaciones[0]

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
        'q': q,
        'rol_filtro': rol_filtro,
        'roles_filtro': ROLES_FILTRO,
    }
    return render(request, 'notificaciones/inbox.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def chat_estado_view(request):
    """Estado ligero del inbox para polling: último mensaje por conversación."""
    periodo = resolver_periodo(request)
    estado = {}
    for item in _resumen_conversaciones(request.user, periodo):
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
    es_admin = request.user.rol == Usuario.Roles.ADMINISTRADOR
    if es_admin:
        usuario_id = request.GET.get('con', '').strip()
        if not usuario_id.isdigit():
            return redirect('administrador:chat')
    else:
        usuario_id = str(request.user.pk)

    destinatario = get_object_or_404(Usuario, pk=int(usuario_id), is_active=True)
    roles_chat = (
        Usuario.Roles.DOCENTE,
        Usuario.Roles.RECEPCION,
        Usuario.Roles.ADMINISTRADOR,
    )
    if es_admin:
        if destinatario.rol not in roles_chat or destinatario.pk == request.user.pk:
            return redirect('administrador:chat')
    elif request.user.rol not in (Usuario.Roles.DOCENTE, Usuario.Roles.RECEPCION):
        raise PermissionDenied('Este chat es solo para docentes y recepción.')

    periodo = resolver_periodo(request)
    sala = sala_de_conversacion(request.user, destinatario)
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
