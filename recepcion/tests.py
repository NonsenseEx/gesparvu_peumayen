import base64
import hashlib
import shutil
import tempfile
from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from administrador.models import Usuario
from apoderado.models import Apoderado, AvisoRetiro
from docente.models import Asistencia, Parvulo

from .models import Retiro

# PNG 1x1 usado como firma canvas en las pruebas del retiro.
FIRMA_PNG = (
    'data:image/png;base64,'
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=='
)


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
