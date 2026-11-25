import shutil
import tempfile
from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from administrador.models import Usuario
from docente.models import InformacionImportante, Parvulo
from recepcion.models import Retiro

from .models import Apoderado, AvisoRetiro


def _foto_png_valida():
    """Genera un PNG mínimo válido para las fotos de prueba."""
    buffer = BytesIO()
    Image.new('RGB', (1, 1), 'white').save(buffer, format='PNG')
    return buffer.getvalue()


class FichaDelApoderadoTest(TestCase):
    """La ficha solo debe mostrar párvulos vinculados al apoderado."""

    def setUp(self):
        self.titular_usuario = Usuario.objects.create_user(
            username='titular1',
            rut='11111111-1',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.otro_usuario = Usuario.objects.create_user(
            username='otro1',
            rut='22222222-2',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.titular_usuario,
            rut='11111111-1',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.otro = Apoderado.objects.create(
            usuario=self.otro_usuario,
            rut='22222222-2',
            nombres='Carlos',
            apellidos='Soto',
            telefono_contacto='+56922222222',
        )
        self.parvulo = Parvulo.objects.create(
            rut='33333444-5',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Usuario.Salas.SALA_1,
            apoderado_titular=self.titular,
        )
        self.url = reverse('apoderado:ficha_parvulo', args=[self.parvulo.pk])
        self.url_editar = reverse('apoderado:editar_parvulo', args=[self.parvulo.pk])

    def test_titular_ve_los_datos_reales_del_parvulo(self):
        self.client.force_login(self.titular_usuario)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['parvulo'], self.parvulo)
        self.assertContains(respuesta, 'Luis')
        self.assertContains(respuesta, '33333444-5')

    def test_apoderado_no_relacionado_recibe_404(self):
        self.client.force_login(self.otro_usuario)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 404)

    def test_tercero_autorizado_tambien_puede_ver_la_ficha(self):
        self.parvulo.terceros_autorizados.add(self.otro)
        self.client.force_login(self.otro_usuario)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)

    def test_el_titular_actualiza_la_ficha_pero_no_la_identidad(self):
        self.client.force_login(self.titular_usuario)

        respuesta = self.client.post(self.url_editar, {
            'detalles_medicos': 'Alergia a la leche.',
            'contacto_emergencia_nombre': 'Ana Pérez',
            'contacto_emergencia_telefono': '+56911111111',
            'contacto_emergencia_parentesco': 'Madre',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.parvulo.refresh_from_db()
        self.assertEqual(self.parvulo.detalles_medicos, 'Alergia a la leche.')
        self.assertEqual(self.parvulo.contacto_emergencia_parentesco, 'Madre')
        self.assertEqual(self.parvulo.nombre, 'Luis')

    def test_un_apoderado_no_relacionado_no_puede_editar(self):
        self.client.force_login(self.otro_usuario)

        respuesta = self.client.post(self.url_editar, {
            'detalles_medicos': 'Dato malicioso.',
        })

        self.assertEqual(respuesta.status_code, 404)
        self.parvulo.refresh_from_db()
        self.assertNotEqual(self.parvulo.detalles_medicos, 'Dato malicioso.')


class GestionesDelTitularTest(TestCase):
    """Información importante, autorizados e historial filtrado por rol."""

    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        ajustes = self.settings(MEDIA_ROOT=self.media_root)
        ajustes.enable()
        self.addCleanup(ajustes.disable)

        self.titular_usuario = Usuario.objects.create_user(
            username='titular-gestion',
            rut='50000001-1',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.titular_usuario,
            rut='50000001-1',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.autorizado_usuario = Usuario.objects.create_user(
            username='autorizado-gestion',
            rut='50000002-2',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.autorizado = Apoderado.objects.create(
            usuario=self.autorizado_usuario,
            rut='50000002-2',
            nombres='Renata',
            apellidos='Soto',
            telefono_contacto='+56922222222',
            es_titular=False,
            foto=SimpleUploadedFile(
                'autorizado.png', _foto_png_valida(), content_type='image/png'
            ),
        )
        self.recepcionista = Usuario.objects.create_user(
            username='recepcion-gestion',
            rut='50000003-3',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.parvulo = Parvulo.objects.create(
            rut='50000004-4',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.SALA_CUNA,
            sala=Usuario.Salas.SALA_1,
            apoderado_titular=self.titular,
        )
        self.client.force_login(self.titular_usuario)

    def test_el_titular_registra_informacion_y_el_autorizado_no_puede(self):
        url = reverse('apoderado:informacion_importante_parvulo', args=[self.parvulo.pk])
        respuesta = self.client.post(url, {
            'fecha': '2026-11-25',
            'hora': '10:30',
            'asunto': 'Cambio de medicación',
            'descripcion': 'Tomar medicamento después del almuerzo.',
        })
        self.assertEqual(respuesta.status_code, 302)

        informacion = InformacionImportante.objects.get()
        self.assertEqual(informacion.parvulo, self.parvulo)
        self.assertEqual(informacion.registrado_por, self.titular)

        self.client.force_login(self.autorizado_usuario)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {
            'fecha': '2026-11-25',
            'hora': '11:00',
            'asunto': 'Intento',
            'descripcion': 'No debería guardarse.',
        }).status_code, 403)
        self.assertEqual(InformacionImportante.objects.count(), 1)

    def test_el_titular_asigna_y_quita_un_autorizado_registrado(self):
        url = reverse('apoderado:autorizados_parvulo', args=[self.parvulo.pk])

        respuesta = self.client.post(url, {'apoderado': self.autorizado.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(self.autorizado, self.parvulo.terceros_autorizados.all())

        respuesta = self.client.post(url, {'quitar': self.autorizado.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertNotIn(self.autorizado, self.parvulo.terceros_autorizados.all())

    def test_el_menu_muestra_las_gestiones_solo_al_titular(self):
        respuesta = self.client.get(reverse('apoderado:dashboard'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse('apoderado:informacion_importante'))
        self.assertContains(respuesta, reverse('apoderado:autorizados'))
        self.assertContains(respuesta, reverse('apoderado:historial_retiros'))

        self.client.force_login(self.autorizado_usuario)
        respuesta = self.client.get(reverse('apoderado:dashboard'))
        self.assertNotContains(respuesta, reverse('apoderado:informacion_importante'))
        self.assertNotContains(respuesta, reverse('apoderado:autorizados'))

    def test_el_historial_separa_retiros_del_titular_y_del_autorizado(self):
        for retirado_por in (self.titular, self.autorizado):
            Retiro.objects.create(
                parvulo=self.parvulo,
                retirado_por=retirado_por,
                recepcionista=self.recepcionista,
                firma_digital='firmas/prueba.png',
            )

        url = reverse('apoderado:historial_retiros')
        todos = self.client.get(url)
        self.assertEqual(todos.status_code, 200)
        self.assertEqual(len(todos.context['retiros']), 2)

        del_titular = self.client.get(url, {'tipo': 'titular'})
        self.assertEqual(len(del_titular.context['retiros']), 1)
        self.assertTrue(del_titular.context['retiros'][0].retiro_del_titular)

        del_autorizado = self.client.get(url, {'tipo': 'autorizado'})
        self.assertEqual(len(del_autorizado.context['retiros']), 1)
        self.assertFalse(del_autorizado.context['retiros'][0].retiro_del_titular)


class AvisoDeRetiroTest(TestCase):
    """El aviso interno se crea y puede marcarse como leído."""

    def setUp(self):
        self.titular_usuario = Usuario.objects.create_user(
            username='titular-aviso',
            rut='60000001-1',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.titular_usuario,
            rut='60000001-1',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.recepcionista = Usuario.objects.create_user(
            username='recepcion-aviso',
            rut='60000002-2',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.parvulo = Parvulo.objects.create(
            rut='60000003-3',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            apoderado_titular=self.titular,
        )
        self.client.force_login(self.titular_usuario)

    def test_marcar_todos_como_leidos(self):
        retiro = Retiro.objects.create(
            parvulo=self.parvulo,
            retirado_por=self.titular,
            recepcionista=self.recepcionista,
            firma_digital='firmas/prueba.png',
        )
        aviso = AvisoRetiro.objects.create(retiro=retiro, destinatario=self.titular)

        respuesta = self.client.post(
            reverse('apoderado:historial_retiros'), {'marcar_leidos': '1'}
        )
        self.assertEqual(respuesta.status_code, 302)
        aviso.refresh_from_db()
        self.assertTrue(aviso.leido)

    def test_un_autorizado_solo_ve_sus_propios_retiros(self):
        autorizado_usuario = Usuario.objects.create_user(
            username='autorizado-aviso',
            rut='60000004-4',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        autorizado = Apoderado.objects.create(
            usuario=autorizado_usuario,
            rut='60000004-4',
            nombres='Renata',
            apellidos='Soto',
            telefono_contacto='+56922222222',
            es_titular=False,
        )
        self.parvulo.terceros_autorizados.add(autorizado)
        retiro = Retiro.objects.create(
            parvulo=self.parvulo,
            retirado_por=autorizado,
            recepcionista=self.recepcionista,
            firma_digital='firmas/prueba.png',
        )
        AvisoRetiro.objects.create(retiro=retiro, destinatario=self.titular)

        self.client.force_login(autorizado_usuario)
        respuesta = self.client.get(reverse('apoderado:historial_retiros'))
        self.assertEqual(len(respuesta.context['retiros']), 1)
        self.assertEqual(respuesta.context['retiros'][0].retirado_por, autorizado)
