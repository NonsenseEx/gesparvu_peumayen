"""Eliminación definitiva de cuentas: anonimización sin romper el historial."""
import hashlib
from datetime import date

from django.test import TestCase
from django.urls import reverse
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from apoderado.models import Apoderado
from docente.models import Asistencia, Parvulo

from .models import EventoAuditoria, Usuario
from .services import cuentas


class EliminacionCuentasTest(TestCase):
    """Opción B: se anonimiza la cuenta y el historial sigue resolviendo."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-eliminacion',
            rut='92000000-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)
        self.objetivo = self._cuenta_desactivada(
            username='docente-eliminacion',
            rut='92000001-2',
            rol=Usuario.Roles.DOCENTE,
        )

    def _cuenta_desactivada(self, username, rut, rol, **extra):
        datos = {
            'username': username,
            'rut': rut,
            'rol': rol,
            'password': 'ClaveSegura123!',
            'first_name': 'Elena',
            'last_name': 'Prueba',
            'email': 'elena@ejemplo.cl',
            'telefono': '+56911111111',
            'is_active': False,
            'tipo_baja': Usuario.TiposBaja.DESACTIVACION,
            'motivo_baja': 'Término de contrato',
        }
        datos.update(extra)
        return Usuario.objects.create_user(**datos)

    def _crear_historial(self, usuario):
        apoderado = Apoderado.objects.create(
            rut='92000010-3',
            nombres='Ana',
            apellidos='Titular',
            telefono_contacto='+56911111111',
        )
        parvulo = Parvulo.objects.create(
            rut='92000011-4',
            nombre='Nicolás',
            apellido='Titular',
            fecha_nacimiento=date(2020, 1, 1),
            sala_nivel='SALA_CUNA',
            apoderado_titular=apoderado,
        )
        asistencia = Asistencia.objects.create(
            parvulo=parvulo,
            docente_responsable=usuario,
        )
        evento = EventoAuditoria.objects.create(
            usuario=usuario,
            accion=EventoAuditoria.Acciones.LOGIN,
        )
        return asistencia, evento

    def test_eliminar_anonimiza_y_libera_el_run(self):
        pk = self.objetivo.pk
        cuentas.eliminar(self.objetivo, self.admin, motivo='Cuenta de prueba')
        self.objetivo.refresh_from_db()

        self.assertTrue(self.objetivo.esta_eliminada)
        self.assertFalse(self.objetivo.is_active)
        self.assertEqual(self.objetivo.username, f'eliminado_{pk}')
        self.assertEqual(self.objetivo.rut, f'ELIM{pk}')
        self.assertEqual(self.objetivo.first_name, 'Cuenta')
        self.assertEqual(self.objetivo.last_name, 'eliminada')
        self.assertEqual(self.objetivo.email, '')
        self.assertIsNone(self.objetivo.telefono)
        self.assertIsNone(self.objetivo.sala)
        self.assertEqual(self.objetivo.sala_nivel, '')
        self.assertFalse(self.objetivo.has_usable_password())
        self.assertEqual(
            self.objetivo.tipo_baja, Usuario.TiposBaja.ELIMINACION
        )
        self.assertEqual(self.objetivo.eliminada_por, self.admin)
        self.assertEqual(self.objetivo.motivo_eliminacion, 'Cuenta de prueba')
        self.assertEqual(self.objetivo.estado_cuenta_display, 'Eliminada')
        self.assertEqual(
            self.objetivo.rut_original_hash,
            hashlib.sha256(b'92000001-2').hexdigest(),
        )

        # El RUN real queda libre para un nuevo registro de la misma persona.
        nuevo = Usuario.objects.create_user(
            username='docente-nuevo',
            rut='92000001-2',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.assertNotEqual(nuevo.pk, pk)

    def test_registra_evento_con_la_identidad_eliminada(self):
        cuentas.eliminar(self.objetivo, self.admin, motivo='Limpieza')

        evento = EventoAuditoria.objects.get(
            accion=EventoAuditoria.Acciones.CUENTA_ELIMINADA
        )
        self.assertEqual(evento.usuario, self.admin)
        self.assertIn('Elena Prueba', evento.detalle)
        self.assertIn('92000001-2', evento.detalle)
        self.assertIn('Limpieza', evento.detalle)

    def test_el_historial_sigue_apuntando_a_la_cuenta(self):
        asistencia, evento_previo = self._crear_historial(self.objetivo)
        pk = self.objetivo.pk

        cuentas.eliminar(self.objetivo, self.admin)

        asistencia.refresh_from_db()
        evento_previo.refresh_from_db()
        self.assertEqual(asistencia.docente_responsable_id, pk)
        self.assertEqual(evento_previo.usuario_id, pk)
        self.assertIn('Cuenta eliminada', str(asistencia.docente_responsable))
        self.assertIn('Cuenta eliminada', str(evento_previo.usuario))

    def test_desvincula_el_perfil_de_apoderado_sin_borrarlo(self):
        perfil = Apoderado.objects.create(
            usuario=self.objetivo,
            rut='92000020-5',
            nombres='Elena',
            apellidos='Prueba',
            telefono_contacto='+56911111111',
        )

        cuentas.eliminar(self.objetivo, self.admin)

        perfil.refresh_from_db()
        self.assertIsNone(perfil.usuario_id)
        self.assertTrue(Apoderado.objects.filter(pk=perfil.pk).exists())

    def test_borra_dispositivos_de_segundo_factor(self):
        TOTPDevice.objects.create(
            user=self.objetivo, name='totp', confirmed=True
        )
        StaticDevice.objects.create(
            user=self.objetivo, name='respaldo', confirmed=True
        )
        pk = self.objetivo.pk

        cuentas.eliminar(self.objetivo, self.admin)

        self.assertFalse(TOTPDevice.objects.filter(user_id=pk).exists())
        self.assertFalse(StaticDevice.objects.filter(user_id=pk).exists())

    def test_no_elimina_cuentas_activas_suspendidas_ni_a_si_mismo(self):
        activa = Usuario.objects.create_user(
            username='activa',
            rut='92000030-6',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        with self.assertRaisesMessage(cuentas.CuentaNoGestionable, 'Desactiva'):
            cuentas.eliminar(activa, self.admin)

        suspendida = self._cuenta_desactivada(
            username='suspendida',
            rut='92000031-7',
            rol=Usuario.Roles.RECEPCION,
            tipo_baja=Usuario.TiposBaja.SUSPENSION,
        )
        with self.assertRaisesMessage(
            cuentas.CuentaNoGestionable, 'desactivadas definitivamente'
        ):
            cuentas.eliminar(suspendida, self.admin)

        with self.assertRaisesMessage(
            cuentas.CuentaNoGestionable, 'tu propia cuenta'
        ):
            cuentas.eliminar(self.admin, self.admin)

    def test_no_se_puede_eliminar_dos_veces_ni_reactivar(self):
        cuentas.eliminar(self.objetivo, self.admin)
        with self.assertRaisesMessage(
            cuentas.CuentaNoGestionable, 'ya no admite cambios'
        ):
            cuentas.eliminar(self.objetivo, self.admin)
        with self.assertRaisesMessage(
            cuentas.CuentaNoGestionable, 'ya no admite cambios'
        ):
            cuentas.reactivar(self.objetivo, self.admin)

    def test_los_listados_ocultan_las_cuentas_eliminadas(self):
        pk = self.objetivo.pk
        cuentas.eliminar(self.objetivo, self.admin)

        usuarios = self.client.get(reverse('administrador:usuarios'))
        self.assertNotContains(usuarios, f'ELIM{pk}')

        docentes = self.client.get(reverse('administrador:docentes'))
        self.assertNotContains(docentes, f'ELIM{pk}')

        desactivadas = self.client.get(
            reverse('administrador:cuentas_suspension'),
            {'estado': 'DESACTIVADA'},
        )
        self.assertNotContains(desactivadas, f'ELIM{pk}')

        eliminadas = self.client.get(
            reverse('administrador:usuarios'),
            {'estado': 'eliminados'},
        )
        self.assertContains(eliminadas, f'ELIM{pk}')

    def test_pantalla_de_confirmacion_exige_el_username(self):
        url = reverse('administrador:cuenta_eliminar', args=[self.objetivo.pk])

        confirmacion = self.client.get(url)
        self.assertEqual(confirmacion.status_code, 200)
        self.assertContains(confirmacion, self.objetivo.username)

        incorrecta = self.client.post(url, {'confirmacion': 'otra-cosa'})
        self.assertEqual(incorrecta.status_code, 200)
        self.objetivo.refresh_from_db()
        self.assertFalse(self.objetivo.esta_eliminada)

        correcta = self.client.post(
            url,
            {'confirmacion': self.objetivo.username, 'motivo': 'Prueba'},
        )
        self.assertEqual(correcta.status_code, 302)
        self.objetivo.refresh_from_db()
        self.assertTrue(self.objetivo.esta_eliminada)

    def test_eliminar_administrador_exige_confirmacion_extra(self):
        otro_admin = self._cuenta_desactivada(
            username='admin-retirado',
            rut='92000040-8',
            rol=Usuario.Roles.ADMINISTRADOR,
        )
        url = reverse('administrador:cuenta_eliminar', args=[otro_admin.pk])

        sin_extra = self.client.post(
            url, {'confirmacion': otro_admin.username}
        )
        self.assertEqual(sin_extra.status_code, 200)
        otro_admin.refresh_from_db()
        self.assertFalse(otro_admin.esta_eliminada)

        sin_casilla = self.client.post(url, {
            'confirmacion': otro_admin.username,
            'confirmacion_admin': 'ELIMINAR ADMIN',
        })
        self.assertEqual(sin_casilla.status_code, 200)
        otro_admin.refresh_from_db()
        self.assertFalse(otro_admin.esta_eliminada)

        completa = self.client.post(url, {
            'confirmacion': otro_admin.username,
            'confirmacion_admin': 'ELIMINAR ADMIN',
            'acepto_advertencia': 'on',
        })
        self.assertEqual(completa.status_code, 302)
        otro_admin.refresh_from_db()
        self.assertTrue(otro_admin.esta_eliminada)

    def test_solo_administracion_puede_eliminar(self):
        otro = Usuario.objects.create_user(
            username='recepcion-activa',
            rut='92000050-9',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.client.force_login(otro)
        respuesta = self.client.get(
            reverse('administrador:cuenta_eliminar', args=[self.objetivo.pk])
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_los_endpoints_de_gestion_ignoran_cuentas_eliminadas(self):
        cuentas.eliminar(self.objetivo, self.admin)
        respuesta = self.client.post(
            reverse('administrador:cuenta_reactivar', args=[self.objetivo.pk])
        )
        self.assertEqual(respuesta.status_code, 404)
        respuesta = self.client.get(
            reverse('administrador:usuario_editar', args=[self.objetivo.pk])
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_manager_separa_visibles_y_eliminadas(self):
        cuentas.eliminar(self.objetivo, self.admin)
        self.assertFalse(
            Usuario.objects.visibles().filter(pk=self.objetivo.pk).exists()
        )
        self.assertTrue(
            Usuario.objects.eliminadas().filter(pk=self.objetivo.pk).exists()
        )
