import json
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from administrador.models import PeriodoEscolar, Usuario, periodo_activo

from .models import Mensaje
from .servicios import (
    CLAVES_PROHIBIDAS,
    LIMITE_HISTORIAL,
    ROLES_MENSAJERIA,
    mensajes_de_hoy,
    sala_admin,
    sala_privada,
    serializar,
    texto_valido,
)


GRUPO_GLOBAL = 'chat_global'
SALA_GLOBAL = 'global'


def _periodo_del_scope(scope):
    """Lee el período de la querystring; si no es válido, usa el activo."""
    parametros = parse_qs((scope.get('query_string') or b'').decode())
    candidato = (parametros.get('periodo') or [''])[0]
    if candidato.isdigit():
        found = PeriodoEscolar.objects.filter(pk=int(candidato)).first()
        if found is not None:
            return found
    return periodo_activo()


class _BaseChatConsumer(AsyncWebsocketConsumer):
    """Comportamiento común: historial acotado al día y validación de texto."""

    grupo = None
    sala = None

    async def connect(self):
        user = self.scope.get('user')
        if not user or not user.is_authenticated or not user.is_active:
            await self.close()
            return
        if not await self.puede_conectar(user):
            await self.close()
            return

        await self.channel_layer.group_add(self.grupo, self.channel_name)
        await self.accept()
        historial = await self.obtener_historial()
        for mensaje in historial:
            mensaje['historico'] = True
            await self.send(text_data=json.dumps(mensaje))

    async def disconnect(self, close_code):
        if self.grupo:
            await self.channel_layer.group_discard(self.grupo, self.channel_name)

    async def chat_message(self, event):
        await self.send(text_data=json.dumps(event['mensaje']))

    async def puede_conectar(self, user):
        """Cada consumer define quién puede entrar a su sala."""
        raise NotImplementedError

    async def obtener_historial(self):
        """Devuelve los mensajes del día ya serializados para el usuario actual."""
        mensajes = await self._mensajes_del_dia()
        return [self.serializar(mensaje) for mensaje in mensajes]

    def serializar(self, mensaje):
        """Serializa con el usuario de la conexión como referencia de 'propio'."""
        return serializar(mensaje, self.scope['user'])

    @database_sync_to_async
    def _mensajes_del_dia(self):
        return mensajes_de_hoy(
            self.sala, _periodo_del_scope(self.scope), LIMITE_HISTORIAL
        )

    def _texto_de(self, data):
        """Acepta solo un campo de texto; rechaza imágenes y adjuntos."""
        if not isinstance(data, dict):
            return ''
        if CLAVES_PROHIBIDAS.intersection(data):
            return ''
        if set(data) - {'mensaje'}:
            return ''
        return texto_valido(data.get('mensaje'))


class ChatPrivadoConsumer(_BaseChatConsumer):
    """Chat del personal operativo y conversaciones privadas entre administradores."""

    async def connect(self):
        self.destinatario_id = int(
            self.scope['url_route']['kwargs']['usuario_id']
        )
        self.sala = None
        self.grupo = None
        await super().connect()

    async def puede_conectar(self, user):
        destinatario = await self._destinatario()
        if destinatario is None or not destinatario.is_active:
            return False

        if user.rol == Usuario.Roles.ADMINISTRADOR:
            if destinatario.rol == Usuario.Roles.ADMINISTRADOR:
                if destinatario.pk == user.pk:
                    return False
                # Sala simétrica: admin1-admin2 es la misma para ambos y no
                # puede ser leída por un tercer administrador.
                self.sala = sala_admin(user.pk, destinatario.pk)
            elif destinatario.rol in (
                Usuario.Roles.DOCENTE,
                Usuario.Roles.RECEPCION,
            ):
                self.sala = sala_privada(destinatario.pk)
            else:
                return False
        elif user.pk == self.destinatario_id and user.rol in (
            Usuario.Roles.DOCENTE,
            Usuario.Roles.RECEPCION,
        ):
            self.sala = sala_privada(user.pk)
        else:
            return False

        self.grupo = self.sala
        return True

    @database_sync_to_async
    def _destinatario(self):
        return Usuario.objects.filter(pk=self.destinatario_id).first()

    async def receive(self, text_data=None, bytes_data=None):
        if bytes_data:
            return
        try:
            data = json.loads(text_data or '{}')
        except (TypeError, ValueError):
            return
        texto = self._texto_de(data)
        if not texto:
            return

        mensaje = await self.guardar_mensaje(texto)
        await self.channel_layer.group_send(
            self.grupo,
            {'type': 'chat_message', 'mensaje': mensaje},
        )

    @database_sync_to_async
    def guardar_mensaje(self, contenido):
        mensaje = Mensaje.objects.create(
            autor=self.scope['user'],
            destinatario_id=self.destinatario_id,
            tipo=Mensaje.Tipos.PRIVADO,
            sala=self.sala,
            contenido=contenido,
            # Las altas siempre van al período activo, no al consultado.
            periodo=periodo_activo(),
        )
        return self.serializar(mensaje)


class ChatGlobalConsumer(_BaseChatConsumer):
    """Aviso global del administrador al personal operativo activo."""

    async def connect(self):
        self.sala = SALA_GLOBAL
        self.grupo = GRUPO_GLOBAL
        await super().connect()

    async def puede_conectar(self, user):
        return user.rol in ROLES_MENSAJERIA

    async def receive(self, text_data=None, bytes_data=None):
        user = self.scope['user']
        if bytes_data or not (
            user.rol == Usuario.Roles.ADMINISTRADOR
        ):
            return
        try:
            data = json.loads(text_data or '{}')
        except (TypeError, ValueError):
            return
        texto = self._texto_de(data)
        if not texto:
            return

        mensaje = await self.guardar_mensaje(texto)
        await self.channel_layer.group_send(
            self.grupo,
            {'type': 'chat_message', 'mensaje': mensaje},
        )

    @database_sync_to_async
    def guardar_mensaje(self, contenido):
        mensaje = Mensaje.objects.create(
            autor=self.scope['user'],
            destinatario=None,
            tipo=Mensaje.Tipos.GLOBAL,
            sala=self.sala,
            contenido=contenido,
            # Las altas siempre van al período activo, no al consultado.
            periodo=periodo_activo(),
        )
        return self.serializar(mensaje)
