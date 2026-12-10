import base64
import hashlib
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from io import BytesIO
from unittest.mock import patch
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from administrador.models import Sala, EventoAuditoria, PeriodoEscolar, Usuario, periodo_activo
from apoderado.models import (
    Apoderado,
    AutorizacionRetiro,
    AvisoRetiro,
    NotificacionApoderado,
)
from docente.models import Asistencia, BloqueAsistencia, Parvulo

from .models import Retiro

# -----------------------------------------------------------------------------
# Firma canvas válida (PNG 1x1) generada con Pillow para las pruebas de retiro.
def _firma_png_base64():
    """Genera una firma PNG mínima pero válida en formato data URL."""
    buffer = BytesIO()
    Image.new('RGB', (1, 1), 'white').save(buffer, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()


FIRMA_PNG = _firma_png_base64()


class AsistenciaYRetiroTest(TestCase):
    """Asistencia, validación de QR y retiro con firma digital."""

    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        ajustes = self.settings(MEDIA_ROOT=self.media_root)
        ajustes.enable()
        self.addCleanup(ajustes.disable)

        self.recepcionista = Usuario.objects.create_user(
            username='recepcion1',
            rut='11111111-1',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.apoderado_usuario = Usuario.objects.create_user(
            username='apoderado1',
            rut='22222222-2',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            usuario=self.apoderado_usuario,
            rut='22222222-2',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56912345678',
            token_qr_actual='token-qr-123',
            token_qr_expira=timezone.now() + timedelta(minutes=10),
        )
        self.parvulo = Parvulo.objects.create(
            rut='22333444-5',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            apoderado_titular=self.apoderado,
        )
        self.client.force_login(self.recepcionista)

    def test_un_parvulo_egresado_no_genera_ingreso(self):
        self.parvulo.activo = False
        self.parvulo.save(update_fields=['activo'])

        respuesta = self.client.post(
            reverse('recepcion:registro_asistencia'), {'rut': '22.333.444-5'}
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(Asistencia.objects.exists())

    def test_marca_asistencia_y_no_duplica_el_mismo_dia(self):
        url = reverse('recepcion:registro_asistencia')

        respuesta = self.client.post(url, {'rut': '22.333.444-5'})
        self.assertEqual(respuesta.status_code, 302)

        asistencia = Asistencia.objects.get()
        self.assertEqual(asistencia.estado, Asistencia.EstadosAsistencia.PRESENTE)
        self.assertEqual(asistencia.fecha, timezone.localdate())
        self.assertIsNotNone(asistencia.hora_ingreso)
        self.parvulo.refresh_from_db()
        self.assertEqual(self.parvulo.estado_actual, Parvulo.Estados.PRESENTE)

        self.client.post(url, {'rut': self.parvulo.rut})
        self.assertEqual(Asistencia.objects.count(), 1)

    def test_el_ingreso_entre_13_y_14_se_asigna_al_ultimo_matutino(self):
        hoy = timezone.localdate()
        ahora = datetime(hoy.year, hoy.month, hoy.day, 13, 42)
        with patch('recepcion.views.timezone.localtime', return_value=ahora):
            respuesta = self.client.post(
                reverse('recepcion:registro_asistencia'),
                {'rut': '22.333.444-5'},
            )

        self.assertEqual(respuesta.status_code, 302)
        registro = Asistencia.objects.get()
        self.assertEqual(registro.bloque.codigo, 'M1213')
        self.assertEqual(str(registro.hora_ingreso), '13:42:00')
        self.assertIn('13:42', registro.justificacion)

    def test_el_dashboard_no_duplica_al_mismo_parvulo_por_bloque(self):
        manana = BloqueAsistencia.objects.get(codigo='M0809')
        tarde = BloqueAsistencia.objects.get(codigo='T1516')
        for bloque, hora in ((manana, '08:15'), (tarde, '15:20')):
            Asistencia.objects.create(
                parvulo=self.parvulo,
                fecha=timezone.localdate(),
                hora_ingreso=hora,
                bloque=bloque,
                estado=Asistencia.EstadosAsistencia.PRESENTE,
            )

        respuesta = self.client.get(reverse('recepcion:dashboard'))

        entradas = [
            movimiento for movimiento in respuesta.context['ultimos_movimientos']
            if movimiento['tipo'] == 'ENTRADA'
        ]
        self.assertEqual(len(entradas), 1)
        self.assertEqual(entradas[0]['hora'], time(15, 20))

    def test_validar_qr_exige_rol_de_recepcion(self):
        self.client.force_login(self.apoderado_usuario)

        respuesta = self.client.post(
            reverse('recepcion:validar_qr'), {'token': 'token-qr-123'}
        )

        self.assertEqual(respuesta.status_code, 403)

    def test_registra_retiro_con_hash_e_invalida_el_qr(self):
        url = reverse('recepcion:confirmar_retiro')

        respuesta = self.client.post(url, {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        })
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.json()['valido'])

        retiro = Retiro.objects.get()
        self.assertEqual(retiro.parvulo, self.parvulo)
        self.assertEqual(retiro.retirado_por, self.apoderado)
        self.assertEqual(retiro.recepcionista, self.recepcionista)
        self.assertTrue(retiro.firma_digital.name.startswith('firmas/'))
        self.assertEqual(
            retiro.hash_firma,
            hashlib.sha256(base64.b64decode(FIRMA_PNG.split(',')[1])).hexdigest(),
        )

        self.parvulo.refresh_from_db()
        self.assertEqual(self.parvulo.estado_actual, Parvulo.Estados.RETIRADO)
        self.apoderado.refresh_from_db()
        self.assertIsNone(self.apoderado.token_qr_actual)
        self.assertIsNone(self.apoderado.token_qr_expira)

        segundo_intento = self.client.post(url, {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        })
        self.assertEqual(segundo_intento.status_code, 410)
        self.assertEqual(Retiro.objects.count(), 1)

    def test_exige_firma_para_confirmar(self):
        respuesta = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': '',
        })

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(Retiro.objects.count(), 0)

    def test_dashboard_incluye_toast_al_confirmar_retiro(self):
        self.client.force_login(self.recepcionista)
        respuesta = self.client.get(reverse('recepcion:dashboard'))

        self.assertContains(respuesta, "window.mostrarToast(respuestaJson.mensaje, 'Retiro confirmado')")

    def test_dashboard_muestra_movimientos_del_dia(self):
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            hora_ingreso='09:15',
            estado=Asistencia.EstadosAsistencia.PRESENTE,
        )
        Retiro.objects.create(
            parvulo=self.parvulo,
            retirado_por=self.apoderado,
            recepcionista=self.recepcionista,
            firma_digital='firmas/prueba.png',
        )

        respuesta = self.client.get(reverse('recepcion:dashboard'))

        self.assertEqual(respuesta.status_code, 200)
        movimientos = respuesta.context['ultimos_movimientos']
        self.assertEqual(
            {movimiento['tipo'] for movimiento in movimientos},
            {'ENTRADA', 'SALIDA'},
        )

    def test_el_historial_diario_muestra_quien_confirmo_la_asistencia(self):
        self.activo = periodo_activo()
        docente = Usuario.objects.create_user(
            username='docente-confirma',
            rut='14141414-1',
            rol=Usuario.Roles.DOCENTE,
            first_name='María',
            last_name='González',
            password='ClaveSegura123!',
        )
        asistencia = Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            hora_ingreso='09:15',
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            docente_responsable=docente,
            periodo=self.activo,
        )

        respuesta = self.client.get(
            reverse('recepcion:registro_asistencia'), {'periodo': self.activo.pk}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Confirmada por')
        self.assertContains(respuesta, docente.get_full_name())
        self.assertEqual(
            respuesta.context['asistencias_hoy'][0].pk, asistencia.pk
        )

    def test_retiro_de_autorizado_crea_aviso_sin_leer_para_el_titular(self):
        autorizado_usuario = Usuario.objects.create_user(
            username='autorizado-qr',
            rut='33334444-5',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        autorizado = Apoderado.objects.create(
            usuario=autorizado_usuario,
            rut='33334444-5',
            nombres='Renata',
            apellidos='Soto',
            telefono_contacto='+56922222222',
            es_titular=False,
            token_qr_actual='token-autorizado-456',
            token_qr_expira=timezone.now() + timedelta(minutes=10),
        )
        self.parvulo.terceros_autorizados.add(autorizado)

        respuesta = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': autorizado.token_qr_actual,
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        })
        self.assertEqual(respuesta.status_code, 200)

        aviso = AvisoRetiro.objects.get()
        self.assertEqual(aviso.destinatario, self.apoderado)
        self.assertFalse(aviso.leido)
        self.assertEqual(aviso.retiro.retirado_por, autorizado)
        notificaciones = NotificacionApoderado.objects.filter(
            tipo=NotificacionApoderado.Tipos.RETIRO_REGISTRADO
        )
        self.assertEqual(notificaciones.count(), 2)
        self.assertEqual(
            {n.destinatario_id for n in notificaciones},
            {self.apoderado.pk, autorizado.pk},
        )

    def test_autorizacion_vencida_bloquea_el_retiro_con_qr(self):
        autorizado_usuario = Usuario.objects.create_user(
            username='autorizado-vencido',
            rut='33334445-6',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        autorizado = Apoderado.objects.create(
            usuario=autorizado_usuario,
            rut='33334445-6',
            nombres='Renata',
            apellidos='Vencida',
            telefono_contacto='+56922222222',
            es_titular=False,
            token_qr_actual='token-vencido-789',
            token_qr_expira=timezone.now() + timedelta(minutes=10),
        )
        AutorizacionRetiro.objects.create(
            parvulo=self.parvulo,
            apoderado=autorizado,
            fecha_vigencia=timezone.localdate() - timedelta(days=1),
        )

        respuesta = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': autorizado.token_qr_actual,
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        })
        self.assertEqual(respuesta.status_code, 403)
        self.assertIn('vencida', respuesta.json()['error'])
        self.assertFalse(Retiro.objects.exists())
        autorizado.refresh_from_db()
        self.assertIsNotNone(autorizado.token_qr_actual)
        self.assertTrue(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.QR_RECHAZADO,
                detalle__contains='autorización vencida',
            ).exists()
        )

    def test_autorizacion_revocada_no_aparece_en_la_validacion_del_qr(self):
        autorizado_usuario = Usuario.objects.create_user(
            username='autorizado-revocado',
            rut='33334446-7',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        autorizado = Apoderado.objects.create(
            usuario=autorizado_usuario,
            rut='33334446-7',
            nombres='Renata',
            apellidos='Revocada',
            telefono_contacto='+56922222222',
            es_titular=False,
            foto=SimpleUploadedFile(
                'autorizado.png',
                base64.b64decode(_firma_png_base64().split(',', 1)[1]),
                content_type='image/png',
            ),
            token_qr_actual='token-revocado-101',
            token_qr_expira=timezone.now() + timedelta(minutes=10),
        )
        AutorizacionRetiro.objects.create(
            parvulo=self.parvulo,
            apoderado=autorizado,
            fecha_vigencia=timezone.localdate() + timedelta(days=5),
            revocada=True,
        )

        validacion = self.client.post(
            reverse('recepcion:validar_qr'),
            data='{"token": "token-revocado-101"}',
            content_type='application/json',
        )
        self.assertEqual(validacion.status_code, 200)
        self.assertEqual(validacion.json()['parvulos'], [])

        confirmacion = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': autorizado.token_qr_actual,
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        })
        self.assertEqual(confirmacion.status_code, 403)
        self.assertIn('revocada', confirmacion.json()['error'])

    def test_qr_vencido_no_valida_ni_confirma(self):
        """Un QR vencido se rechaza tanto al escanearlo como al confirmar."""
        self.apoderado.token_qr_expira = timezone.now() - timedelta(minutes=1)
        self.apoderado.save(update_fields=['token_qr_expira'])

        validacion = self.client.post(
            reverse('recepcion:validar_qr'), {'token': 'token-qr-123'}
        )
        confirmacion = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        })

        self.assertEqual(validacion.status_code, 410)
        self.assertEqual(confirmacion.status_code, 410)
        self.assertEqual(Retiro.objects.count(), 0)

    def test_formato_de_firma_no_permitido_se_rechaza(self):
        """Solo se aceptan PNG/JPEG; un GIF nunca crea un retiro."""
        respuesta = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': 'data:image/gif;base64,R0lGODlhAQABAAAAACw=',
        })

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('no permitido', respuesta.json()['error'])
        self.assertEqual(Retiro.objects.count(), 0)

    def test_firma_de_imagen_corrupta_se_rechaza(self):
        """Un payload que no es una imagen real se rechaza sin crear el retiro."""
        respuesta = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': 'data:image/png;base64,' + base64.b64encode(b'no-es-png').decode(),
        })

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('imagen válida', respuesta.json()['error'])
        self.assertEqual(Retiro.objects.count(), 0)

    def test_firma_demasiado_grande_se_rechaza(self):
        """El tamaño máximo configurable de la firma se respeta."""
        with self.settings(FIRMA_MAX_BYTES=10):
            respuesta = self.client.post(reverse('recepcion:confirmar_retiro'), {
                'token': 'token-qr-123',
                'parvulo': self.parvulo.pk,
                'firma': FIRMA_PNG,
            })

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('grande', respuesta.json()['error'])
        self.assertEqual(Retiro.objects.count(), 0)

    def test_verificar_integridad_firma_detecta_modificacion(self):
        """El hash permite detectar que el archivo de firma fue alterado."""
        self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        })
        retiro = Retiro.objects.get()
        self.assertTrue(retiro.verificar_integridad_firma())

        # Simula alteraci?n: el hash guardado ya no coincide con la firma.
        retiro.hash_firma = '0' * 64
        retiro.save(update_fields=['hash_firma'])
        self.assertFalse(Retiro.objects.get(pk=retiro.pk).verificar_integridad_firma())

    def test_retiro_genera_evento_de_auditoria_y_periodo(self):
        """Cada retiro queda trazado con usuario, IP, párvulo y período activo."""
        respuesta = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        }, REMOTE_ADDR='10.0.0.5')

        self.assertEqual(respuesta.status_code, 200)
        evento = EventoAuditoria.objects.get()
        self.assertEqual(evento.usuario, self.recepcionista)
        self.assertEqual(evento.parvulo, self.parvulo)
        self.assertEqual(evento.accion, EventoAuditoria.Acciones.RETIRAR_QR)
        self.assertEqual(evento.ip, '10.0.0.5')

        retiro = Retiro.objects.get()
        self.assertIsNotNone(retiro.periodo)
        self.assertTrue(retiro.periodo.activo)
        self.assertEqual(AvisoRetiro.objects.get().periodo, retiro.periodo)

    def test_rol_apoderado_no_puede_confirmar_retiro(self):
        """Un apoderado no tiene permisos para validar ni confirmar retiros."""
        self.client.force_login(self.apoderado_usuario)
        respuesta = self.client.post(reverse('recepcion:confirmar_retiro'), {
            'token': 'token-qr-123',
            'parvulo': self.parvulo.pk,
            'firma': FIRMA_PNG,
        })

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(Retiro.objects.count(), 0)


class PeriodosRecepcionTest(TestCase):
    """Recepción consulta por período pero siempre marca ingresos en el activo."""

    def setUp(self):
        self.recepcionista = Usuario.objects.create_user(
            username='recepcion-periodos',
            rut='51515151-5',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='52525252-5',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.parvulo = Parvulo.objects.create(
            rut='53535353-5',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            apoderado_titular=self.apoderado,
        )
        self.activo = periodo_activo()
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)
        self.client.force_login(self.recepcionista)

    def test_recepcion_no_ve_el_selector_de_periodos(self):
        """Solo administración puede revisar semestres pasados o futuros."""
        respuesta = self.client.get(reverse('recepcion:dashboard'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'id="periodoSelector"')
        self.assertNotContains(respuesta, '2026 · 1° semestre')

    def test_recepcion_ignora_el_periodo_del_get_y_sesion(self):
        """El histórico queda oculto aunque llegue por GET o por sesión."""
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            hora_ingreso='09:00',
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            periodo=self.historico,
        )
        sesion = self.client.session
        sesion['periodo_escolar_id'] = self.historico.pk
        sesion.save()

        pasado = self.client.get(
            reverse('recepcion:dashboard'), {'periodo': self.historico.pk}
        )
        presente = self.client.get(
            reverse('recepcion:dashboard'), {'periodo': self.activo.pk}
        )
        listado_pasado = self.client.get(
            reverse('recepcion:registro_asistencia'), {'periodo': self.historico.pk}
        )

        self.assertEqual(pasado.context['ultimos_movimientos'], [])
        self.assertEqual(presente.context['ultimos_movimientos'], [])
        self.assertEqual(len(listado_pasado.context['asistencias_hoy']), 0)
        self.assertNotIn('periodo_escolar_id', self.client.session)

    def test_el_marcaje_nuevo_se_guarda_en_el_periodo_activo(self):
        """El ingreso por RUN ignora el período que se esté revisando."""
        url = f"{reverse('recepcion:registro_asistencia')}?periodo={self.historico.pk}"

        respuesta = self.client.post(url, {'rut': self.parvulo.rut})

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Asistencia.objects.get().periodo, self.activo)
        self.assertIn(f'periodo={self.activo.pk}', respuesta.url)


class ChatDeRecepcionTest(TestCase):
    """Recepción accede a su chat privado, sin el canal compartido anterior."""

    def setUp(self):
        self.recepcionista = Usuario.objects.create_user(
            username='recepcion-chat-test',
            rut='54545454-5',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.recepcionista)

    def test_el_dashboard_enlaza_el_chat_y_no_incrusta_el_canal_viejo(self):
        respuesta = self.client.get(reverse('recepcion:dashboard'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse('recepcion:chat'))
        self.assertNotContains(respuesta, 'id="chat-docente"')

    def test_la_recepcion_ve_su_conversacion_aislada(self):
        respuesta = self.client.get(reverse('recepcion:chat'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.context['sala'], f'privado_{self.recepcionista.pk}'
        )
        self.assertContains(respuesta, 'Chat con administración')
        self.assertNotContains(respuesta, 'type="file"')


class ListaYComprobanteDeRetirosTest(TestCase):
    """La lista de retiros es un historial del día, no una cola de solicitudes."""

    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        ajustes = self.settings(MEDIA_ROOT=self.media_root)
        ajustes.enable()
        self.addCleanup(ajustes.disable)

        self.recepcionista = Usuario.objects.create_user(
            username='recepcion-lista',
            rut='61616161-6',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.admin = Usuario.objects.create_user(
            username='admin-lista',
            rut='62626262-6',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.docente = Usuario.objects.create_user(
            username='docente-lista',
            rut='63636363-6',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.apoderado_usuario = Usuario.objects.create_user(
            username='titular-lista',
            rut='64646464-6',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.apoderado_usuario,
            rut='64646464-6',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
            es_titular=True,
        )
        self.autorizado = Apoderado.objects.create(
            rut='65656565-6',
            nombres='Carlos',
            apellidos='Soto',
            telefono_contacto='+56922222222',
            es_titular=False,
        )
        self.parvulo = Parvulo.objects.create(
            rut='66666666-6',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.titular,
        )
        self.parvulo.terceros_autorizados.add(self.autorizado)
        self.otro_parvulo = Parvulo.objects.create(
            rut='67676767-6',
            nombre='Marta',
            apellido='Díaz',
            fecha_nacimiento=date(2020, 8, 1),
            sala_nivel=Parvulo.Niveles.TRANSICION,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_7),
            apoderado_titular=self.titular,
        )
        self.activo = periodo_activo()
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)
        self.url = reverse('recepcion:lista_retiros')
        self.client.force_login(self.recepcionista)

    def _crear_retiro(self, parvulo=None, apoderado=None, periodo=None, cuando=None):
        contenido = base64.b64decode(FIRMA_PNG.split(',', 1)[1])
        firma = SimpleUploadedFile(
            'firma.png', contenido, content_type='image/png'
        )
        retiro = Retiro.objects.create(
            parvulo=parvulo or self.parvulo,
            retirado_por=apoderado or self.titular,
            recepcionista=self.recepcionista,
            firma_digital=firma,
            hash_firma=hashlib.sha256(contenido).hexdigest(),
            periodo=periodo or self.activo,
        )
        if cuando is not None:
            Retiro.objects.filter(pk=retiro.pk).update(fecha_hora=cuando)
            retiro.refresh_from_db()
        return retiro

    def test_la_lista_separa_los_retiros_de_hoy_por_periodo(self):
        """La separación por período se usa desde administración."""
        admin = Usuario.objects.create_user(
            username='admin-periodos-retiros',
            rut='68686868-8',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(admin)
        de_hoy = self._crear_retiro()
        de_hoy_historico = self._crear_retiro(periodo=self.historico)
        self._crear_retiro(
            cuando=timezone.now() - timedelta(days=1)
        )

        presente = self.client.get(self.url, {'periodo': self.activo.pk})
        pasado = self.client.get(self.url, {'periodo': self.historico.pk})

        self.assertEqual(presente.status_code, 200)
        self.assertEqual(
            [fila['retiro'].pk for fila in presente.context['retiros']],
            [de_hoy.pk],
        )
        self.assertEqual(
            [fila['retiro'].pk for fila in pasado.context['retiros']],
            [de_hoy_historico.pk],
        )
        self.assertEqual(presente.context['total'], 1)
        self.assertEqual(presente.context['titulares'], 1)
        self.assertEqual(presente.context['autorizados'], 0)
        self.assertTrue(presente.context['retiros'][0]['firma_valida'])

    def test_la_lista_filtra_por_sala_y_cuenta_autorizados(self):
        self._crear_retiro()
        de_siete = self._crear_retiro(
            parvulo=self.otro_parvulo, apoderado=self.autorizado
        )

        filtrada = self.client.get(self.url, {'sala': Usuario.Salas.SALA_3})
        completa = self.client.get(self.url)

        self.assertEqual(
            [fila['retiro'].pk for fila in filtrada.context['retiros']],
            [Retiro.objects.filter(parvulo=self.parvulo).get().pk],
        )
        self.assertEqual(completa.context['total'], 2)
        self.assertEqual(completa.context['titulares'], 1)
        self.assertEqual(completa.context['autorizados'], 1)
        self.assertContains(completa, 'Lista de retiros de hoy')
        self.assertContains(completa, reverse(
            'recepcion:comprobante_retiro', args=[de_siete.pk]
        ))

    def test_el_comprobante_es_imprimible_y_muestra_la_firma_verificada(self):
        retiro = self._crear_retiro()
        url = reverse('recepcion:comprobante_retiro', args=[retiro.pk])

        respuesta = self.client.get(url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Luis Gómez')
        self.assertContains(respuesta, 'Ana Pérez')
        self.assertContains(respuesta, 'Firma verificada')
        self.assertContains(respuesta, 'window.print()')
        self.assertContains(respuesta, '@media print')

    def test_roles_no_autorizados_no_ven_la_lista_ni_el_comprobante(self):
        retiro = self._crear_retiro()
        comprobante = reverse('recepcion:comprobante_retiro', args=[retiro.pk])

        for usuario in (self.docente, self.apoderado_usuario):
            with self.subTest(usuario=usuario.username):
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(self.url).status_code, 403)
                self.assertEqual(self.client.get(comprobante).status_code, 403)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(comprobante).status_code, 200)

