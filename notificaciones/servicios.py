"""Servicios compartidos por vistas y consumers de la mensajería interna."""
from django.utils import timezone

from administrador.models import Usuario

from .models import Mensaje


ROLES_MENSAJERIA = (
    Usuario.Roles.ADMINISTRADOR,
    Usuario.Roles.DOCENTE,
    Usuario.Roles.RECEPCION,
)
MAX_LONGITUD_MENSAJE = 1000
LIMITE_HISTORIAL = 50
CLAVES_PROHIBIDAS = {'imagen', 'archivo', 'adjunto', 'attachment', 'file', 'foto'}


def sala_privada(usuario_id):
    """Devuelve la clave de sala de la conversación de un usuario."""
    return f'privado_{usuario_id}'


def sala_admin(usuario_a, usuario_b):
    """Sala privada y simétrica para la conversación entre dos administradores."""
    menor, mayor = sorted((int(usuario_a), int(usuario_b)))
    return f'admin_{menor}_{mayor}'


def sala_de_conversacion(usuario_actual, destinatario):
    """Sala que corresponde según el rol del destinatario.

    Las conversaciones con docentes y recepción siguen siendo compartidas por
    todo el equipo administrativo. Entre administradores se usa una sala de par
    para que solo esos dos usuarios puedan leerla.
    """
    if destinatario.rol == Usuario.Roles.ADMINISTRADOR:
        return sala_admin(usuario_actual.pk, destinatario.pk)
    return sala_privada(destinatario.pk)


def sala_es_global(sala):
    """Indica si la sala corresponde al aviso global."""
    return sala == 'global'


def limpiar_mensajes_viejos():
    """Elimina los mensajes de jornadas anteriores (borrado diferido diario)."""
    eliminados, _ = Mensaje.objects.filter(
        fecha_hora__date__lt=timezone.localdate()
    ).delete()
    return eliminados


def mensajes_de_hoy(sala, periodo=None, limite=LIMITE_HISTORIAL, limpiar=True):
    """Historial del día para una sala, ordenado por hora y opcionalmente por período."""
    if limpiar:
        limpiar_mensajes_viejos()
    consulta = Mensaje.objects.filter(
        sala=sala,
        fecha_hora__date=timezone.localdate(),
    )
    if periodo is not None:
        consulta = consulta.filter(periodo=periodo)
    return list(
        consulta.select_related('autor', 'destinatario').order_by('fecha_hora')[:limite]
    )


def serializar(mensaje, usuario):
    """Convierte un mensaje en el payload usado por el WebSocket."""
    autor = mensaje.autor
    autor_id = autor.pk
    return {
        'id': mensaje.pk,
        'autor_id': autor_id,
        'autor': autor.get_full_name() or autor.username,
        'rol': autor.get_rol_display(),
        'origen': autor.rol,
        'contenido': mensaje.contenido,
        'fecha_hora': timezone.localtime(mensaje.fecha_hora).strftime('%H:%M'),
        'tipo': mensaje.tipo,
        'propio': autor_id == usuario.pk,
    }


def texto_valido(valor):
    """Valida el único contenido aceptado: texto plano no vacío y acotado."""
    if not isinstance(valor, str):
        return ''
    texto = valor.strip()
    if not texto or len(texto) > MAX_LONGITUD_MENSAJE:
        return ''
    return texto
