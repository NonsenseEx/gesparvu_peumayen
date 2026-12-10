"""Pruebas de la mensajería interna: vistas, permisos, borrado diario y WebSocket."""
from datetime import date, timedelta

from asgiref.sync import async_to_sync
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.core.management import call_command
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from administrador.models import PeriodoEscolar, Usuario, periodo_activo

from .models import Mensaje
from .routing import websocket_urlpatterns
from .servicios import sala_admin, sala_privada


def _crear_usuario(username, rol, rut, **extra):
    """Crea un usuario operativo con contraseña válida."""
    return Usuario.objects.create_user(
        username=username,
        rut=rut,
        rol=rol,
        password='ClaveSegura123!',
        **extra,
    )


def _asegurar_periodos():
    """Re-siembra los períodos tras el flush de cada TransactionTestCase."""
    activo = PeriodoEscolar.objects.filter(activo=True).first()
    historico = PeriodoEscolar.objects.exclude(activo=True).first()
    if activo is None or historico is None:
        PeriodoEscolar.objects.all().delete()
        PeriodoEscolar.objects.create(
            anio=2026, semestre=1,
            fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 6, 30),
        )
        activo = PeriodoEscolar.objects.create(
            anio=2026, semestre=2,
            fecha_inicio=date(2026, 7, 1), fecha_fin=date(2026, 12, 31),
            activo=True,
        )
        historico = PeriodoEscolar.objects.exclude(pk=activo.pk).first()
    return activo, historico


class ChatPrivadoViewTest(TestCase):
    """El chat aislado y el inbox respetan roles y muestran solo su sala."""

    def setUp(self):
        self.admin = _crear_usuario('admin-chat', Usuario.Roles.ADMINISTRADOR, '71111111-1')
        self.docente = _crear_usuario('docente-chat', Usuario.Roles.DOCENTE, '72222222-2')
        self.recepcion = _crear_usuario('recepcion-chat', Usuario.Roles.RECEPCION, '73333333-3')
        self.apoderado = _crear_usuario('apoderado-chat', Usuario.Roles.APODERADO, '74444444-4')

    def test_el_docente_ve_su_propia_conversacion_aislada(self):
        self.client.force_login(self.docente)

        respuesta = self.client.get(reverse('docente:chat'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Chat con administración')
        self.assertEqual(respuesta.context['sala'], sala_privada(self.docente.pk))
        self.assertEqual(respuesta.context['destinatario'], self.docente)
        self.assertNotContains(respuesta, 'type="file"')

    def test_el_docente_no_puede_abrir_la_conversacion_de_otro_por_get(self):
        self.client.force_login(self.docente)

        respuesta = self.client.get(
            reverse('docente:chat'), {'con': self.recepcion.pk}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['sala'], sala_privada(self.docente.pk))

    def test_un_apoderado_no_puede_entrar_al_chat(self):
        self.client.force_login(self.apoderado)

        respuesta = self.client.get(reverse('docente:chat'))

        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Mensaje.objects.exists())

    def test_el_inbox_del_admin_lista_solo_personal_operativo(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('administrador:chat'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Mensajería interna')
        self.assertEqual(
            {item['usuario'].pk for item in respuesta.context['conversaciones']},
            {self.docente.pk, self.recepcion.pk},
        )

    def test_el_admin_abre_una_conversacion_y_ve_solo_sus_mensajes(self):
        mensaje = Mensaje.objects.create(
            autor=self.docente,
            destinatario=self.docente,
            sala=sala_privada(self.docente.pk),
            contenido='Consulta de la sala 3',
        )
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('administrador:chat'), {'con': self.docente.pk}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([m.pk for m in respuesta.context['mensajes']], [mensaje.pk])
        self.assertContains(respuesta, 'Consulta de la sala 3')

    def test_el_estado_del_inbox_devuelve_json_para_polling(self):
        Mensaje.objects.create(
            autor=self.docente,
            destinatario=self.docente,
            sala=sala_privada(self.docente.pk),
            contenido='Ultimo mensaje',
        )
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('administrador:chat_estado'))

        self.assertEqual(respuesta.status_code, 200)
        estado = respuesta.json()['conversaciones'][str(self.docente.pk)]
        self.assertEqual(estado['contenido'], 'Ultimo mensaje')
        self.assertTrue(estado['hora'])

    def test_un_docente_no_puede_consultar_el_estado_del_inbox(self):
        self.client.force_login(self.docente)

        respuesta = self.client.get(reverse('administrador:chat_estado'))

        self.assertEqual(respuesta.status_code, 403)


class ChatAdminAdminTest(TestCase):
    """Búsqueda, filtros y salas privadas 1:1 entre administradores."""

    def setUp(self):
        self.admin = _crear_usuario(
            'admin-aa-1', Usuario.Roles.ADMINISTRADOR, '91111111-1'
        )
        self.admin2 = _crear_usuario(
            'admin-aa-2', Usuario.Roles.ADMINISTRADOR, '92222222-2',
            first_name='Beatriz', last_name='Admin',
        )
        self.admin3 = _crear_usuario(
            'admin-aa-3', Usuario.Roles.ADMINISTRADOR, '93333333-3'
        )
        self.docente = _crear_usuario(
            'docente-aa', Usuario.Roles.DOCENTE, '94444444-4',
            first_name='Carla', last_name='Docente',
        )
        self.recepcion = _crear_usuario(
            'recepcion-aa', Usuario.Roles.RECEPCION, '95555555-5'
        )

    def test_el_inbox_incluye_a_los_demas_administradores(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('administrador:chat'))

        self.assertEqual(respuesta.status_code, 200)
        visibles = {
            item['usuario'].pk for item in respuesta.context['conversaciones']
        }
        self.assertEqual(
            visibles, {self.admin2.pk, self.admin3.pk, self.docente.pk, self.recepcion.pk}
        )
        self.assertNotIn(self.admin.pk, visibles)

    def test_la_busqueda_filtra_por_nombre(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('administrador:chat'), {'q': 'Beatriz'}
        )

        visibles = [
            item['usuario'].pk for item in respuesta.context['conversaciones']
        ]
        self.assertEqual(visibles, [self.admin2.pk])

    def test_la_busqueda_filtra_por_run(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('administrador:chat'), {'q': '94444444'}
        )

        visibles = [
            item['usuario'].pk for item in respuesta.context['conversaciones']
        ]
        self.assertEqual(visibles, [self.docente.pk])

    def test_el_filtro_por_rol_muestra_solo_administradores(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('administrador:chat'), {'rol': Usuario.Roles.ADMINISTRADOR}
        )

        visibles = {
            item['usuario'].pk for item in respuesta.context['conversaciones']
        }
        self.assertEqual(visibles, {self.admin2.pk, self.admin3.pk})

    def test_la_conversacion_abierta_se_conserva_al_filtrar(self):
        Mensaje.objects.create(
            autor=self.docente,
            destinatario=self.docente,
            sala=sala_privada(self.docente.pk),
            contenido='Mensaje del docente',
        )
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('administrador:chat'),
            {'con': self.docente.pk, 'rol': Usuario.Roles.ADMINISTRADOR},
        )

        self.assertEqual(respuesta.context['seleccionado']['usuario'], self.docente)
        self.assertEqual(
            [m.contenido for m in respuesta.context['mensajes']],
            ['Mensaje del docente'],
        )

    def test_el_chat_entre_admins_usa_la_sala_de_par(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('administrador:chat'), {'con': self.admin2.pk}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.context['seleccionado']['sala'],
            sala_admin(self.admin.pk, self.admin2.pk),
        )

    def test_el_inbox_no_permite_seleccionar_al_propio_admin(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('administrador:chat'), {'con': self.admin.pk}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotEqual(
            respuesta.context['seleccionado']['usuario'].pk, self.admin.pk
        )

    def test_el_estado_del_inbox_incluye_la_sala_de_par(self):
        Mensaje.objects.create(
            autor=self.admin,
            destinatario=self.admin2,
            sala=sala_admin(self.admin.pk, self.admin2.pk),
            contenido='Solo para admin 2',
        )
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('administrador:chat_estado'))

        self.assertEqual(respuesta.status_code, 200)
        estado = respuesta.json()['conversaciones'][str(self.admin2.pk)]
        self.assertEqual(estado['contenido'], 'Solo para admin 2')


class AvisoGlobalViewTest(TestCase):
    """El aviso de emergencia llega al personal activo y expira con el día."""

    def setUp(self):
        self.admin = _crear_usuario('admin-global', Usuario.Roles.ADMINISTRADOR, '75555555-5')
        self.docente = _crear_usuario('docente-global', Usuario.Roles.DOCENTE, '76666666-6')

    def test_el_admin_publica_un_aviso_global_en_el_periodo_activo(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('administrador:aviso_global'), {'mensaje': 'Evacuación inmediata'}
        )

        self.assertEqual(respuesta.status_code, 302)
        aviso = Mensaje.objects.get()
        self.assertEqual(aviso.contenido, 'Evacuación inmediata')
        self.assertEqual(aviso.tipo, Mensaje.Tipos.GLOBAL)
        self.assertEqual(aviso.sala, 'global')
        self.assertIsNone(aviso.destinatario)
        self.assertEqual(aviso.periodo, periodo_activo())

    def test_un_aviso_vacio_no_se_guarda(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('administrador:aviso_global'), {'mensaje': '   '}
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(Mensaje.objects.exists())

    def test_un_aviso_no_acepta_imagenes_ni_adjuntos(self):
        """El campo de texto es el único permitido."""
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('administrador:aviso_global'),
            {'mensaje': 'Aviso', 'imagen': 'data:image/png;base64,AAAA'},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(Mensaje.objects.exists())

    def test_un_docente_no_puede_publicar_un_aviso_global(self):
        self.client.force_login(self.docente)

        respuesta = self.client.post(
            reverse('administrador:aviso_global'), {'mensaje': 'Falso aviso'}
        )

        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Mensaje.objects.exists())

    def test_un_get_no_publica_el_aviso(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('administrador:aviso_global'), {'mensaje': 'No debería guardarse'}
        )

        self.assertEqual(respuesta.status_code, 405)
        self.assertFalse(Mensaje.objects.exists())


class LimpiezaDiariaTest(TestCase):
    """Los mensajes se borran al cambiar de jornada y por comando explícito."""

    def setUp(self):
        self.admin = _crear_usuario('admin-limpieza', Usuario.Roles.ADMINISTRADOR, '77777777-7')
        self.docente = _crear_usuario('docente-limpieza', Usuario.Roles.DOCENTE, '78888888-8')
        self.client.force_login(self.docente)

    def _crear_mensaje(self, fecha, sala=None):
        mensaje = Mensaje.objects.create(
            autor=self.docente,
            destinatario=self.docente,
            sala=sala or sala_privada(self.docente.pk),
            contenido='Mensaje de prueba',
        )
        Mensaje.objects.filter(pk=mensaje.pk).update(fecha_hora=fecha)
        return mensaje

    def test_los_mensajes_de_otro_dia_se_borran_al_entrar_al_chat(self):
        viejo = self._crear_mensaje(timezone.now() - timedelta(days=1))
        actual = self._crear_mensaje(timezone.now())

        self.client.get(reverse('docente:chat'))

        self.assertFalse(Mensaje.objects.filter(pk=viejo.pk).exists())
        self.assertTrue(Mensaje.objects.filter(pk=actual.pk).exists())

    def test_el_comando_borra_solo_los_mensajes_anteriores(self):
        viejo = self._crear_mensaje(timezone.now() - timedelta(days=2), sala='global')
        actual = self._crear_mensaje(timezone.now(), sala='global')

        call_command('limpiar_chat_diario')

        self.assertFalse(Mensaje.objects.filter(pk=viejo.pk).exists())
        self.assertTrue(Mensaje.objects.filter(pk=actual.pk).exists())


class MensajeriaPorPeriodoTest(TestCase):
    """El historial respeta ?periodo= pero las altas van siempre al activo."""

    def setUp(self):
        self.admin = _crear_usuario('admin-periodos-chat', Usuario.Roles.ADMINISTRADOR, '79999999-9')
        self.docente = _crear_usuario('doc-periodos-chat', Usuario.Roles.DOCENTE, '80000000-0')
        self.activo, self.historico = _asegurar_periodos()
        self.client.force_login(self.docente)

    def test_el_historial_del_docente_es_siempre_del_periodo_activo(self):
        actual = Mensaje.objects.create(
            autor=self.docente,
            destinatario=self.docente,
            sala=sala_privada(self.docente.pk),
            contenido='Mensaje del activo',
            periodo=self.activo,
        )
        historico = Mensaje.objects.create(
            autor=self.docente,
            destinatario=self.docente,
            sala=sala_privada(self.docente.pk),
            contenido='Mensaje del histórico',
            periodo=self.historico,
        )

        respuesta = self.client.get(
            reverse('docente:chat'), {'periodo': self.historico.pk}
        )

        self.assertEqual([m.pk for m in respuesta.context['mensajes']], [actual.pk])
        self.assertNotIn(historico, respuesta.context['mensajes'])

    def test_el_aviso_nuevo_va_al_activo_aunque_se_consulte_otro_periodo(self):
        self.client.force_login(self.admin)

        self.client.post(
            reverse('administrador:aviso_global'),
            {'mensaje': 'Emergencia', 'periodo': self.historico.pk},
        )

        self.assertEqual(Mensaje.objects.get().periodo, self.activo)


def _communicator(path, usuario):
    """Conecta un consumer inyectando el usuario sin pasar por AuthMiddlewareStack."""
    async def application(scope, receive, send):
        scope['user'] = usuario
        scope['session'] = {}
        await URLRouter(websocket_urlpatterns)(scope, receive, send)

    return WebsocketCommunicator(application, path)


class ChatPrivadoWebSocketTest(TransactionTestCase):
    """El socket privado aísla salas, valida texto y guarda en el período activo."""

    def setUp(self):
        self.admin = _crear_usuario('ws-admin', Usuario.Roles.ADMINISTRADOR, '81111111-1')
        self.docente = _crear_usuario('ws-docente', Usuario.Roles.DOCENTE, '82222222-2')
        self.otro = _crear_usuario('ws-otro', Usuario.Roles.DOCENTE, '83333333-3')
        self.activo, self.historico = _asegurar_periodos()

    def test_el_docente_recibe_historial_y_envia_texto_a_su_sala(self):
        Mensaje.objects.create(
            autor=self.admin,
            destinatario=self.docente,
            sala=sala_privada(self.docente.pk),
            contenido='Buenos días',
        )

        async def conversar():
            comunicador = _communicator(
                f'/ws/chat/privado/{self.docente.pk}/', self.docente
            )
            conectado, _ = await comunicador.connect()
            self.assertTrue(conectado)
            historico = await comunicador.receive_json_from()
            await comunicador.send_json_to({'mensaje': 'Listo, gracias'})
            recibido = await comunicador.receive_json_from()
            await comunicador.disconnect()
            return historico, recibido

        historico, recibido = async_to_sync(conversar)()
        self.assertEqual(historico['contenido'], 'Buenos días')
        self.assertTrue(historico['historico'])
        self.assertFalse(historico['propio'])
        self.assertEqual(recibido['contenido'], 'Listo, gracias')
        self.assertTrue(recibido['propio'])

        mensaje = Mensaje.objects.get(contenido='Listo, gracias')
        self.assertEqual(mensaje.destinatario, self.docente)
        self.assertEqual(mensaje.sala, sala_privada(self.docente.pk))
        self.assertEqual(mensaje.periodo, self.activo)

    def test_un_docente_no_puede_conectarse_a_otra_sala(self):
        async def intentar():
            comunicador = _communicator(
                f'/ws/chat/privado/{self.otro.pk}/', self.docente
            )
            conectado, _ = await comunicador.connect()
            await comunicador.disconnect()
            return conectado

        self.assertFalse(async_to_sync(intentar)())

    def test_el_admin_puede_abrir_y_escribir_en_cualquier_conversacion(self):
        async def conversar():
            comunicador = _communicator(
                f'/ws/chat/privado/{self.docente.pk}/', self.admin
            )
            conectado, _ = await comunicador.connect()
            self.assertTrue(conectado)
            await comunicador.send_json_to({'mensaje': 'Aviso privado'})
            recibido = await comunicador.receive_json_from()
            await comunicador.disconnect()
            return recibido

        recibido = async_to_sync(conversar)()
        self.assertEqual(recibido['autor_id'], self.admin.pk)
        self.assertTrue(recibido['propio'])

        mensaje = Mensaje.objects.get()
        self.assertEqual(mensaje.destinatario, self.docente)
        self.assertEqual(mensaje.autor, self.admin)

    def test_las_imagenes_y_adjuntos_se_rechazan(self):
        async def intentar():
            comunicador = _communicator(
                f'/ws/chat/privado/{self.docente.pk}/', self.docente
            )
            conectado, _ = await comunicador.connect()
            self.assertTrue(conectado)
            await comunicador.send_json_to({'imagen': 'data:image/png;base64,AAAA'})
            await comunicador.send_json_to({'archivo': 'informe.pdf'})
            await comunicador.send_json_to({'mensaje': 'Ok', 'adjunto': 'x.png'})
            await comunicador.receive_nothing()
            await comunicador.disconnect()

        async_to_sync(intentar)()
        self.assertFalse(Mensaje.objects.exists())

    def test_las_altas_van_al_activo_aunque_el_socket_consulte_otro_periodo(self):
        async def conversar():
            comunicador = _communicator(
                f'/ws/chat/privado/{self.docente.pk}/?periodo={self.historico.pk}',
                self.docente,
            )
            conectado, _ = await comunicador.connect()
            self.assertTrue(conectado)
            await comunicador.send_json_to({'mensaje': 'Mensaje en histórico'})
            await comunicador.receive_json_from()
            await comunicador.disconnect()

        async_to_sync(conversar)()
        self.assertEqual(Mensaje.objects.get().periodo, self.activo)


class ChatAdminAdminWebSocketTest(TransactionTestCase):
    """La sala de par aísla la conversación entre dos administradores."""

    def setUp(self):
        self.admin = _crear_usuario(
            'ws-aa-1', Usuario.Roles.ADMINISTRADOR, '96666666-6'
        )
        self.admin2 = _crear_usuario(
            'ws-aa-2', Usuario.Roles.ADMINISTRADOR, '97777777-7'
        )
        self.admin3 = _crear_usuario(
            'ws-aa-3', Usuario.Roles.ADMINISTRADOR, '98888888-8'
        )
        self.activo, self.historico = _asegurar_periodos()

    def test_dos_admins_comparten_la_misma_sala_privada(self):
        async def conversar():
            comunicador = _communicator(
                f'/ws/chat/privado/{self.admin2.pk}/', self.admin
            )
            conectado, _ = await comunicador.connect()
            self.assertTrue(conectado)
            await comunicador.send_json_to({'mensaje': 'Hola par'})
            recibido = await comunicador.receive_json_from()
            await comunicador.disconnect()
            return recibido

        recibido = async_to_sync(conversar)()
        self.assertEqual(recibido['contenido'], 'Hola par')

        mensaje = Mensaje.objects.get()
        self.assertEqual(
            mensaje.sala, sala_admin(self.admin.pk, self.admin2.pk)
        )
        self.assertEqual(mensaje.destinatario, self.admin2)

    def test_un_tercer_admin_no_ve_la_conversacion_de_otro_par(self):
        Mensaje.objects.create(
            autor=self.admin,
            destinatario=self.admin2,
            sala=sala_admin(self.admin.pk, self.admin2.pk),
            contenido='Conversación privada',
        )

        async def intentar():
            comunicador = _communicator(
                f'/ws/chat/privado/{self.admin2.pk}/', self.admin3
            )
            conectado, _ = await comunicador.connect()
            self.assertTrue(conectado)
            await comunicador.receive_nothing()
            await comunicador.disconnect()

        async_to_sync(intentar)()


class ChatGlobalWebSocketTest(TransactionTestCase):
    """El aviso global llega al personal operativo y nunca a apoderados."""

    def setUp(self):
        self.admin = _crear_usuario('ws-global-admin', Usuario.Roles.ADMINISTRADOR, '84444444-4')
        self.docente = _crear_usuario('ws-global-doc', Usuario.Roles.DOCENTE, '85555555-5')
        self.recepcion = _crear_usuario('ws-global-rec', Usuario.Roles.RECEPCION, '86666666-6')
        self.apoderado = _crear_usuario('ws-global-apo', Usuario.Roles.APODERADO, '87777777-7')
        self.activo, _ = _asegurar_periodos()

    def test_el_aviso_llega_a_docente_y_recepcion(self):
        async def conversar():
            comunicadores = [
                _communicator('/ws/chat/global/', usuario)
                for usuario in (self.admin, self.docente, self.recepcion)
            ]
            for comunicador in comunicadores:
                conectado, _ = await comunicador.connect()
                self.assertTrue(conectado)
            await comunicadores[0].send_json_to({'mensaje': 'Emergencia: cierre'})
            recibidos = []
            for comunicador in comunicadores:
                recibidos.append(await comunicador.receive_json_from())
                await comunicador.disconnect()
            return recibidos

        recibidos = async_to_sync(conversar)()
        for recibido in recibidos:
            self.assertEqual(recibido['contenido'], 'Emergencia: cierre')
            self.assertEqual(recibido['tipo'], 'GLOBAL')
        self.assertEqual(Mensaje.objects.get().sala, 'global')

    def test_un_apoderado_no_puede_conectarse_al_canal_global(self):
        async def intentar():
            comunicador = _communicator('/ws/chat/global/', self.apoderado)
            conectado, _ = await comunicador.connect()
            await comunicador.disconnect()
            return conectado

        self.assertFalse(async_to_sync(intentar)())

    def test_un_docente_no_puede_enviar_un_aviso_global(self):
        async def intentar():
            comunicador = _communicator('/ws/chat/global/', self.docente)
            conectado, _ = await comunicador.connect()
            self.assertTrue(conectado)
            await comunicador.send_json_to({'mensaje': 'Falso aviso'})
            await comunicador.receive_nothing()
            await comunicador.disconnect()

        async_to_sync(intentar)()
        self.assertFalse(Mensaje.objects.exists())
