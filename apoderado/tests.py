import shutil
import tempfile
from datetime import date, datetime, timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from administrador.models import Sala, EventoAuditoria, PeriodoEscolar, Usuario, periodo_activo
from docente.models import InformacionImportante, ObservacionPersonal, Parvulo
from recepcion.models import Retiro

from .models import Apoderado, AutorizacionRetiro, AvisoRetiro, NotificacionApoderado
from .notificaciones_service import (
    crear_notificacion,
    notificar_retiro,
)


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
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_1),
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
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_1),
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

    def test_el_titular_asigna_y_revoca_un_autorizado_registrado(self):
        url = reverse('apoderado:autorizados_parvulo', args=[self.parvulo.pk])
        vigencia = (timezone.localdate() + timedelta(days=30)).isoformat()

        respuesta = self.client.post(
            url, {'apoderado': self.autorizado.pk, 'fecha_vigencia': vigencia}
        )
        self.assertEqual(respuesta.status_code, 302)
        autorizacion = AutorizacionRetiro.objects.get(
            parvulo=self.parvulo, apoderado=self.autorizado
        )
        self.assertTrue(autorizacion.vigente)
        self.assertEqual(autorizacion.estado, 'Vigente')

        respuesta = self.client.post(url, {'revocar': self.autorizado.pk})
        self.assertEqual(respuesta.status_code, 302)
        autorizacion.refresh_from_db()
        self.assertTrue(autorizacion.revocada)
        self.assertFalse(autorizacion.vigente)
        self.assertEqual(autorizacion.estado, 'Revocada')

    def test_la_fecha_de_vigencia_rechaza_fechas_fuera_de_rango(self):
        url = reverse('apoderado:autorizados_parvulo', args=[self.parvulo.pk])
        pasada = (timezone.localdate() - timedelta(days=1)).isoformat()
        lejana = (timezone.localdate() + timedelta(days=366)).isoformat()

        for fecha in (pasada, lejana):
            respuesta = self.client.post(
                url, {'apoderado': self.autorizado.pk, 'fecha_vigencia': fecha}
            )
            self.assertEqual(respuesta.status_code, 200)
            self.assertTrue(respuesta.context['form'].errors)

        self.assertFalse(
            AutorizacionRetiro.objects.filter(parvulo=self.parvulo).exists()
        )

    def test_estados_vigente_vencida_revocada_y_sin_vencimiento(self):
        hoy = timezone.localdate()
        AutorizacionRetiro.objects.create(
            parvulo=self.parvulo, apoderado=self.autorizado, fecha_vigencia=None
        )
        self.assertEqual(
            AutorizacionRetiro.objects.vigentes().filter(parvulo=self.parvulo).count(), 1
        )
        self.assertEqual(
            AutorizacionRetiro.objects.get(parvulo=self.parvulo).estado,
            'Sin vencimiento',
        )

        AutorizacionRetiro.objects.filter(parvulo=self.parvulo).update(
            fecha_vigencia=hoy - timedelta(days=1)
        )
        autorizacion = AutorizacionRetiro.objects.get(parvulo=self.parvulo)
        self.assertEqual(autorizacion.estado, 'Vencida')
        self.assertFalse(autorizacion.vigente)
        self.assertEqual(
            AutorizacionRetiro.objects.vigentes().filter(parvulo=self.parvulo).count(), 0
        )

        autorizacion.revocada = True
        autorizacion.save(update_fields=['revocada'])
        self.assertEqual(
            AutorizacionRetiro.objects.get(parvulo=self.parvulo).estado, 'Revocada'
        )

    def test_reactivar_autorizacion_revocada_no_duplica_la_fila(self):
        url = reverse('apoderado:autorizados_parvulo', args=[self.parvulo.pk])
        fecha = (timezone.localdate() + timedelta(days=40)).isoformat()
        self.client.post(
            url, {'apoderado': self.autorizado.pk, 'fecha_vigencia': fecha}
        )
        self.client.post(url, {'revocar': self.autorizado.pk})
        nueva_fecha = (timezone.localdate() + timedelta(days=60)).isoformat()
        self.client.post(
            url, {'apoderado': self.autorizado.pk, 'fecha_vigencia': nueva_fecha}
        )

        autorizaciones = AutorizacionRetiro.objects.filter(parvulo=self.parvulo)
        self.assertEqual(autorizaciones.count(), 1)
        autorizacion = autorizaciones.get()
        self.assertFalse(autorizacion.revocada)
        self.assertEqual(autorizacion.fecha_vigencia.isoformat(), nueva_fecha)
        self.assertEqual(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.ALTA_AUTORIZADO
            ).count(),
            2,
        )

    def test_administracion_revoca_y_recepcion_no_puede_gestionar(self):
        url = reverse('administrador:autorizados_parvulo', args=[self.parvulo.pk])
        self.client.force_login(self.recepcionista)
        self.assertEqual(self.client.get(url).status_code, 403)

        administrador = Usuario.objects.create_user(
            username='admin-autorizados',
            rut='50000009-9',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        autorizacion = AutorizacionRetiro.objects.create(
            parvulo=self.parvulo,
            apoderado=self.autorizado,
            fecha_vigencia=timezone.localdate() + timedelta(days=10),
        )
        self.client.force_login(administrador)
        self.assertEqual(self.client.get(url).status_code, 200)
        respuesta = self.client.post(url, {'revocar': autorizacion.pk})
        self.assertEqual(respuesta.status_code, 302)
        autorizacion.refresh_from_db()
        self.assertTrue(autorizacion.revocada)
        self.assertEqual(
            autorizacion.motivo_revocacion, 'Revocada por administración'
        )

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


class AvisosParaToastTest(TestCase):
    """El endpoint JSON expone sólo avisos nuevos del titular para toasts."""

    def setUp(self):
        self.titular_usuario = Usuario.objects.create_user(
            username='titular-toast',
            rut='65000001-1',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.titular_usuario,
            rut='65000001-1',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.otro_usuario = Usuario.objects.create_user(
            username='otro-toast',
            rut='65000002-2',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.otro_apoderado = Apoderado.objects.create(
            usuario=self.otro_usuario,
            rut='65000002-2',
            nombres='Luis',
            apellidos='Soto',
            telefono_contacto='+56922222222',
        )
        self.recepcionista = Usuario.objects.create_user(
            username='recepcion-toast',
            rut='65000004-4',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.parvulo = Parvulo.objects.create(
            rut='65000003-3',
            nombre='Luis',
            apellido='Pérez',
            fecha_nacimiento=date(2020, 3, 10),
            sala_nivel=Parvulo.Niveles.SALA_CUNA,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_1),
            apoderado_titular=self.titular,
        )

        def crear_retiro():
            return Retiro.objects.create(
                parvulo=self.parvulo,
                retirado_por=self.titular,
                recepcionista=self.recepcionista,
                firma_digital='firmas/prueba.png',
                sala=Usuario.Salas.SALA_1,
            )

        retiro = crear_retiro()
        self.aviso = AvisoRetiro.objects.create(retiro=retiro, destinatario=self.titular)
        self.notificacion = notificar_retiro(retiro, self.titular)

        otro_retiro = crear_retiro()
        AvisoRetiro.objects.create(
            retiro=otro_retiro, destinatario=self.otro_apoderado
        )
        notificar_retiro(otro_retiro, self.otro_apoderado)

        retiro_leido = crear_retiro()
        self.aviso_leido = AvisoRetiro.objects.create(
            retiro=retiro_leido, destinatario=self.titular, leido=True
        )
        notificacion_leida = notificar_retiro(retiro_leido, self.titular)
        notificacion_leida.leido = True
        notificacion_leida.save(update_fields=['leido'])
        self.url = reverse('apoderado:avisos_nuevos')

    def test_devuelve_solo_avisos_nuevos_del_titular(self):
        self.client.force_login(self.titular_usuario)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()['avisos']
        self.assertEqual([aviso['id'] for aviso in datos], [self.notificacion.pk])
        self.assertEqual(datos[0]['titulo'], 'Retiro registrado')
        self.assertEqual(datos[0]['tipo'], 'RETIRO_REGISTRADO')
        self.assertIn('Luis Pérez', datos[0]['mensaje'])
        self.aviso.refresh_from_db()
        self.assertFalse(self.aviso.leido)
        self.assertFalse(self.notificacion.leido)

    def test_requiere_perfil_de_apoderado(self):
        self.client.force_login(self.recepcionista)

        self.assertEqual(self.client.get(self.url).status_code, 403)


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
        AvisoRetiro.objects.create(retiro=retiro, destinatario=self.titular)
        notificacion = notificar_retiro(retiro, self.titular)

        respuesta = self.client.post(
            reverse('apoderado:historial_retiros'), {'marcar_leidos': '1'}
        )
        self.assertEqual(respuesta.status_code, 302)
        notificacion.refresh_from_db()
        self.assertTrue(notificacion.leido)
        self.assertIsNotNone(notificacion.leido_en)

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


class FiltrosDelApoderadoTest(TestCase):
    """El portal del apoderado consulta por período, tipo y rango de fechas."""

    def setUp(self):
        self.titular_usuario = Usuario.objects.create_user(
            username='titular-filtros',
            rut='12222333-4',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.titular_usuario,
            rut='12222333-4',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.recepcionista = Usuario.objects.create_user(
            username='recepcion-filtros',
            rut='13333444-5',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.parvulo = Parvulo.objects.create(
            rut='14444555-6',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk='3'),
            apoderado_titular=self.titular,
        )
        self.activo = periodo_activo()
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)
        self.url = reverse('apoderado:historial_retiros')
        self.client.force_login(self.titular_usuario)

    def _crear_retiro(self, periodo, cuando=None):
        retiro = Retiro.objects.create(
            parvulo=self.parvulo,
            retirado_por=self.titular,
            recepcionista=self.recepcionista,
            firma_digital='firmas/prueba.png',
            periodo=periodo,
        )
        if cuando is not None:
            Retiro.objects.filter(pk=retiro.pk).update(fecha_hora=cuando)
            retiro.refresh_from_db()
        return retiro

    def test_el_apoderado_siempre_ve_solo_el_periodo_activo(self):
        """El ?periodo= histórico se ignora: no hay acceso a otros semestres."""
        self._crear_retiro(self.historico)
        reciente = self._crear_retiro(self.activo)

        pasado = self.client.get(self.url, {'periodo': self.historico.pk})
        presente = self.client.get(self.url, {'periodo': self.activo.pk})

        self.assertEqual([r.pk for r in pasado.context['retiros']], [reciente.pk])
        self.assertEqual([r.pk for r in presente.context['retiros']], [reciente.pk])

    def test_el_historial_filtra_por_rango_de_fechas(self):
        """El rango YYYY-MM-DD reduce los retiros del período consultado."""
        viejo = self._crear_retiro(
            self.activo, timezone.make_aware(datetime(2026, 3, 15, 10, 0))
        )
        actual = self._crear_retiro(
            self.activo, timezone.make_aware(datetime(2026, 8, 20, 10, 0))
        )

        marzo = self.client.get(
            self.url, {'desde': '2026-03-01', 'hasta': '2026-03-31'}
        )
        self.assertEqual([r.pk for r in marzo.context['retiros']], [viejo.pk])

        todos = self.client.get(self.url, {'desde': 'no-fecha', 'hasta': ''})
        self.assertEqual(
            {r.pk for r in todos.context['retiros']}, {viejo.pk, actual.pk}
        )

    def test_el_historial_filtra_por_sala_y_parvulo(self):
        """Los retiros se separan por sala y por párvulo sin mezclarlos."""
        otro = Parvulo.objects.create(
            rut='16666777-8',
            nombre='Marta',
            apellido='Díaz',
            fecha_nacimiento=date(2020, 8, 1),
            sala_nivel=Parvulo.Niveles.TRANSICION,
            sala=Sala.objects.get(pk='7'),
            apoderado_titular=self.titular,
        )
        retiro_tres = self._crear_retiro(self.activo)
        retiro_siete = Retiro.objects.create(
            parvulo=otro,
            retirado_por=self.titular,
            recepcionista=self.recepcionista,
            firma_digital='firmas/prueba.png',
            periodo=self.activo,
        )

        por_sala = self.client.get(self.url, {'sala': '7'})
        self.assertEqual([r.pk for r in por_sala.context['retiros']], [retiro_siete.pk])

        por_parvulo = self.client.get(self.url, {'parvulo': self.parvulo.pk})
        self.assertEqual([r.pk for r in por_parvulo.context['retiros']], [retiro_tres.pk])

    def test_los_filtros_sobreviven_al_marcar_todos_como_leidos(self):
        """El POST conserva los filtros y marca las notificaciones de retiro."""
        retiro = self._crear_retiro(self.historico)
        notificacion = notificar_retiro(retiro, self.titular)

        respuesta = self.client.post(self.url, {
            'marcar_leidos': '1',
            'periodo': self.historico.pk,
            'sala': '3',
            'parvulo': self.parvulo.pk,
            'tipo': 'titular',
            'desde': '2026-03-01',
            'hasta': '2026-03-31',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(f'periodo={self.activo.pk}', respuesta.url)
        self.assertIn('sala=3', respuesta.url)
        self.assertIn(f'parvulo={self.parvulo.pk}', respuesta.url)
        self.assertIn('tipo=titular', respuesta.url)
        self.assertIn('desde=2026-03-01', respuesta.url)
        notificacion.refresh_from_db()
        self.assertTrue(notificacion.leido)

    def test_el_dashboard_del_apoderado_usa_siempre_el_periodo_activo(self):
        """Ni el GET ni la sesión permiten ver retiros de otros semestres."""
        self._crear_retiro(self.historico)
        self._crear_retiro(self.activo)

        pasado = self.client.get(
            reverse('apoderado:dashboard'), {'periodo': self.historico.pk}
        )
        presente = self.client.get(
            reverse('apoderado:dashboard'), {'periodo': self.activo.pk}
        )

        self.assertEqual(len(pasado.context['retiros_recientes']), 1)
        self.assertEqual(pasado.context['retiros_recientes'][0].periodo, self.activo)
        self.assertEqual(len(presente.context['retiros_recientes']), 1)
        self.assertEqual(presente.context['retiros_recientes'][0].periodo, self.activo)

    def test_la_informacion_nueva_va_al_activo_aunque_se_consulte_otro(self):
        """Las altas siempre se etiquetan con 2026-2, nunca con el período leído."""
        url = f"{reverse('apoderado:informacion_importante_parvulo', args=[self.parvulo.pk])}?periodo={self.historico.pk}"

        respuesta = self.client.post(url, {
            'fecha': '2026-11-26',
            'hora': '10:30',
            'asunto': 'Control',
            'descripcion': 'Información de prueba.',
        })

        self.assertEqual(respuesta.status_code, 302)
        informacion = InformacionImportante.objects.get()
        self.assertEqual(informacion.periodo, self.activo)
        self.assertIn(f'periodo={self.activo.pk}', respuesta.url)


class AvisoIndividualTest(TestCase):
    """Marcar un aviso leído es una acción POST y solo la puede hacer su dueño."""

    def setUp(self):
        self.titular_usuario = Usuario.objects.create_user(
            username='titular-aviso-ind',
            rut='15555666-7',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.titular_usuario,
            rut='15555666-7',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.otro_usuario = Usuario.objects.create_user(
            username='otro-aviso-ind',
            rut='16666777-8',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.otro = Apoderado.objects.create(
            usuario=self.otro_usuario,
            rut='16666777-8',
            nombres='Carlos',
            apellidos='Soto',
            telefono_contacto='+56922222222',
        )
        self.recepcionista = Usuario.objects.create_user(
            username='recepcion-aviso-ind',
            rut='17777888-9',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.parvulo = Parvulo.objects.create(
            rut='18888999-0',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            apoderado_titular=self.titular,
        )

    def _crear_aviso(self, destinatario):
        retiro = Retiro.objects.create(
            parvulo=self.parvulo,
            retirado_por=self.titular,
            recepcionista=self.recepcionista,
            firma_digital='firmas/prueba.png',
        )
        AvisoRetiro.objects.create(retiro=retiro, destinatario=destinatario)
        return notificar_retiro(retiro, destinatario)

    def test_el_dueno_puede_marcar_un_aviso_y_volver_al_historial(self):
        aviso = self._crear_aviso(self.titular)
        self.client.force_login(self.titular_usuario)

        respuesta = self.client.post(
            reverse('apoderado:aviso_marcar_leido', args=[aviso.pk]),
            {'next': reverse('apoderado:historial_retiros')},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, reverse('apoderado:historial_retiros'))
        aviso.refresh_from_db()
        self.assertTrue(aviso.leido)
        self.assertIsNotNone(aviso.leido_en)

    def test_un_apoderado_no_puede_marcar_el_aviso_de_otro(self):
        aviso = self._crear_aviso(self.otro)
        self.client.force_login(self.titular_usuario)

        respuesta = self.client.post(
            reverse('apoderado:aviso_marcar_leido', args=[aviso.pk])
        )

        self.assertEqual(respuesta.status_code, 404)
        self.assertFalse(NotificacionApoderado.objects.get(pk=aviso.pk).leido)

    def test_un_next_externo_no_desvia_la_redireccion(self):
        aviso = self._crear_aviso(self.titular)
        self.client.force_login(self.titular_usuario)

        respuesta = self.client.post(
            reverse('apoderado:aviso_marcar_leido', args=[aviso.pk]),
            {'next': 'https://ejemplo-malicioso.com/'},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, reverse('apoderado:notificaciones'))


class BandejaDeNotificacionesTest(TestCase):
    """Toda modificación interna queda en la bandeja in-app del apoderado."""

    def setUp(self):
        self.titular_usuario = Usuario.objects.create_user(
            username='titular-bandeja',
            rut='17777777-7',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.titular_usuario,
            rut='17777777-7',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.otro_usuario = Usuario.objects.create_user(
            username='otro-bandeja',
            rut='18888888-8',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.otro = Apoderado.objects.create(
            usuario=self.otro_usuario,
            rut='18888888-8',
            nombres='Renata',
            apellidos='Soto',
            telefono_contacto='+56922222222',
            es_titular=False,
        )
        self.admin = Usuario.objects.create_user(
            username='admin-bandeja',
            rut='19999999-9',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.parvulo = Parvulo.objects.create(
            rut='16666666-6',
            nombre='Luis',
            apellido='Pérez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            apoderado_titular=self.titular,
        )
        self.url = reverse('apoderado:notificaciones')
        self.client.force_login(self.titular_usuario)

    def test_la_bandeja_es_privada_y_filtra_por_tipo_y_estado(self):
        perfil = crear_notificacion(
            self.titular,
            NotificacionApoderado.Tipos.PERFIL_ACTUALIZADO,
            'Actualizaron tus datos',
            'Revisa tu perfil.',
            actor=self.admin,
        )
        ficha = crear_notificacion(
            self.titular,
            NotificacionApoderado.Tipos.FICHA_ACTUALIZADA,
            'Ficha actualizada',
            'La ficha de Luis Pérez fue actualizada.',
            actor=self.admin,
            parvulo=self.parvulo,
        )
        crear_notificacion(
            self.otro,
            NotificacionApoderado.Tipos.PERFIL_ACTUALIZADO,
            'Ajena',
            'No debería verse.',
        )

        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context['notificaciones'].object_list), 2)
        self.assertContains(respuesta, 'Actualizaron tus datos')
        self.assertContains(respuesta, 'Ficha actualizada')
        self.assertNotContains(respuesta, 'No debería verse.')
        self.assertContains(respuesta, '2 sin leer')

        por_tipo = self.client.get(self.url, {'tipo': 'PERFIL_ACTUALIZADO'})
        self.assertEqual(len(por_tipo.context['notificaciones'].object_list), 1)

        perfil.leido = True
        perfil.leido_en = timezone.now()
        perfil.save(update_fields=['leido', 'leido_en'])
        sin_leer = self.client.get(self.url, {'estado': 'sin_leer'})
        leidas = self.client.get(self.url, {'estado': 'leidas'})
        self.assertEqual([n.pk for n in sin_leer.context['notificaciones']], [ficha.pk])
        self.assertEqual([n.pk for n in leidas.context['notificaciones']], [perfil.pk])

    def test_marcar_todos_y_marcar_individual_dejan_fecha(self):
        primera = crear_notificacion(
            self.titular,
            NotificacionApoderado.Tipos.PERFIL_ACTUALIZADO,
            'Perfil', 'Cambio en el perfil.',
        )
        segunda = crear_notificacion(
            self.titular,
            NotificacionApoderado.Tipos.FICHA_ACTUALIZADA,
            'Ficha', 'Cambio en la ficha.',
            parvulo=self.parvulo,
        )

        respuesta = self.client.post(
            self.url, {'marcar_todos': '1', 'tipo': 'PERFIL_ACTUALIZADO'}
        )
        self.assertEqual(respuesta.status_code, 302)
        primera.refresh_from_db()
        segunda.refresh_from_db()
        self.assertTrue(primera.leido)
        self.assertIsNotNone(primera.leido_en)
        self.assertFalse(segunda.leido)

        respuesta = self.client.post(
            reverse('apoderado:aviso_marcar_leido', args=[segunda.pk])
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, self.url)
        segunda.refresh_from_db()
        self.assertTrue(segunda.leido)
        self.assertIsNotNone(segunda.leido_en)

    def test_el_toast_entrega_tipo_y_destino_de_la_bandeja(self):
        crear_notificacion(
            self.titular,
            NotificacionApoderado.Tipos.FOTO_PENDIENTE,
            'Falta tu foto',
            'Súbela para generar tu QR.',
            url=reverse('apoderado:generar_qr'),
        )
        datos = self.client.get(reverse('apoderado:avisos_nuevos')).json()['avisos']

        self.assertEqual(len(datos), 1)
        self.assertEqual(datos[0]['tipo'], 'FOTO_PENDIENTE')
        self.assertEqual(datos[0]['url'], reverse('apoderado:generar_qr'))
        self.assertEqual(datos[0]['titulo'], 'Falta tu foto')

    def test_alta_y_revocacion_de_autorizado_avisan_a_ambos(self):
        autorizado_usuario = Usuario.objects.create_user(
            username='autorizado-bandeja',
            rut='15555555-5',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        autorizado = Apoderado.objects.create(
            usuario=autorizado_usuario,
            rut='15555555-5',
            nombres='Luis',
            apellidos='Soto',
            telefono_contacto='+56933333333',
            es_titular=False,
            foto=SimpleUploadedFile(
                'foto.png', _foto_png_valida(), content_type='image/png'
            ),
        )
        url = reverse('apoderado:autorizados_parvulo', args=[self.parvulo.pk])
        vigencia = timezone.localdate() + timedelta(days=30)

        respuesta = self.client.post(url, {
            'apoderado': autorizado.pk,
            'fecha_vigencia': vigencia.isoformat(),
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(self.titular.notificaciones.filter(
            tipo=NotificacionApoderado.Tipos.AUTORIZADO_ALTA
        ).exists())
        self.assertTrue(autorizado.notificaciones.filter(
            tipo=NotificacionApoderado.Tipos.AUTORIZADO_ASIGNADO
        ).exists())

        respuesta = self.client.post(url, {'revocar': autorizado.pk})
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(self.titular.notificaciones.filter(
            tipo=NotificacionApoderado.Tipos.AUTORIZADO_REVOCACION
        ).exists())
        self.assertTrue(autorizado.notificaciones.filter(
            tipo=NotificacionApoderado.Tipos.AUTORIZADO_REVOCADO
        ).exists())


class AnotacionesDelTitularTest(TestCase):
    """Solo el titular ve las anotaciones y puede acusar recibo de ellas."""

    def setUp(self):
        self.titular_usuario = Usuario.objects.create_user(
            username='titular-anot',
            rut='17171717-1',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.autorizado_usuario = Usuario.objects.create_user(
            username='autorizado-anot',
            rut='18181818-1',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.docente = Usuario.objects.create_user(
            username='docente-anot-ap',
            rut='19191919-1',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=self.titular_usuario,
            rut='17171717-1',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.autorizado = Apoderado.objects.create(
            usuario=self.autorizado_usuario,
            rut='18181818-1',
            nombres='Carlos',
            apellidos='Soto',
            telefono_contacto='+56922222222',
        )
        self.parvulo = Parvulo.objects.create(
            rut='20202020-1',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk='3'),
            apoderado_titular=self.titular,
        )
        self.parvulo.terceros_autorizados.add(self.autorizado)
        self.activo = periodo_activo()
        self.ficha_url = reverse('apoderado:ficha_parvulo', args=[self.parvulo.pk])
        self.anotacion = ObservacionPersonal.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.docente,
            gravedad=ObservacionPersonal.Gravedades.MEDIA,
            descripcion='Anotación visible para la familia.',
            fecha=date(2026, 11, 20),
            hora='10:30',
            periodo=self.activo,
        )

    def test_el_titular_ve_la_anotacion_y_puede_acusar_recibo(self):
        self.client.force_login(self.titular_usuario)
        ficha = self.client.get(self.ficha_url)

        self.assertContains(ficha, 'Anotación visible para la familia.')
        self.assertContains(ficha, 'Confirmar que lo leí')

        respuesta = self.client.post(
            reverse('apoderado:acusar_observacion', args=[self.anotacion.pk]),
            {'periodo': self.activo.pk},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.anotacion.refresh_from_db()
        self.assertEqual(self.anotacion.estado, ObservacionPersonal.Estados.ACUSADA)
        self.assertEqual(self.anotacion.acusada_por, self.titular)
        self.assertIsNotNone(self.anotacion.acusada_en)
        self.assertEqual(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.ACUSAR_ANOTACION
            ).count(),
            1,
        )
        ficha = self.client.get(self.ficha_url)
        self.assertContains(ficha, 'Usted confirmó lectura')

    def test_un_tercero_autorizado_no_ve_ni_acusa_la_anotacion(self):
        self.client.force_login(self.autorizado_usuario)

        ficha = self.client.get(self.ficha_url)
        self.assertEqual(ficha.status_code, 200)
        self.assertNotContains(ficha, 'Anotación visible para la familia.')
        self.assertNotContains(ficha, 'Confirmar que lo leí')

        respuesta = self.client.post(
            reverse('apoderado:acusar_observacion', args=[self.anotacion.pk]), {}
        )
        self.assertEqual(respuesta.status_code, 403)
        self.anotacion.refresh_from_db()
        self.assertEqual(self.anotacion.estado, ObservacionPersonal.Estados.PENDIENTE)

    def test_una_anotacion_retirada_no_aparece_en_el_portal(self):
        self.anotacion.estado = ObservacionPersonal.Estados.RETIRADA
        self.anotacion.save(update_fields=['estado'])
        self.client.force_login(self.titular_usuario)

        ficha = self.client.get(self.ficha_url)

        self.assertNotContains(ficha, 'Anotación visible para la familia.')
        self.assertContains(ficha, 'No hay anotaciones en este período')

    def test_un_apoderado_no_relacionado_no_puede_acusar(self):
        otro_usuario = Usuario.objects.create_user(
            username='otro-anot',
            rut='21212121-1',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.client.force_login(otro_usuario)

        respuesta = self.client.post(
            reverse('apoderado:acusar_observacion', args=[self.anotacion.pk]), {}
        )

        self.assertEqual(respuesta.status_code, 403)
        self.anotacion.refresh_from_db()
        self.assertEqual(self.anotacion.estado, ObservacionPersonal.Estados.PENDIENTE)
