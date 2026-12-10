"""Pruebas del módulo de emergencia y del bloqueo de asistencia."""
from datetime import date
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from administrador.models import (
    BloqueoAsistencia,
    ComunicacionEmergencia,
    ContactoEmergenciaDirectorio,
    EmergenciaPISE,
    EventoAuditoria,
    Sala,
    Usuario,
)
from administrador.services.emergencias import (
    asistencia_bloqueada,
    declarar_emergencia,
    finalizar_emergencia,
)
from apoderado.models import Apoderado, NotificacionApoderado
from docente.models import Asistencia, BloqueAsistencia, Parvulo


def _crear_usuario(username, rol, rut, **extra):
    return Usuario.objects.create_user(
        username=username,
        rut=rut,
        rol=rol,
        password='ClaveSegura123!',
        **extra,
    )


class BaseEmergenciaTest(TestCase):
    def setUp(self):
        self.sala = Sala.objects.get(pk=Usuario.Salas.SALA_3)
        self.admin = _crear_usuario(
            'admin-emergencia', Usuario.Roles.ADMINISTRADOR, '91000001-1'
        )
        self.docente = _crear_usuario(
            'docente-emergencia',
            Usuario.Roles.DOCENTE,
            '91000002-2',
            sala=self.sala,
            sala_nivel=Usuario.Salas.nivel_de(self.sala.pk),
        )
        self.recepcion = _crear_usuario(
            'recepcion-emergencia', Usuario.Roles.RECEPCION, '91000003-3'
        )
        self.apoderado_usuario = _crear_usuario(
            'apoderado-emergencia', Usuario.Roles.APODERADO, '91000004-4'
        )
        self.apoderado = Apoderado.objects.create(
            usuario=self.apoderado_usuario,
            rut='92000004-4',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.parvulo = Parvulo.objects.create(
            rut='93000005-5',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Usuario.Salas.nivel_de(self.sala.pk),
            sala=self.sala,
            apoderado_titular=self.apoderado,
            contacto_emergencia_nombre='María Gómez',
            contacto_emergencia_telefono='+56922222222',
            contacto_emergencia_parentesco='Madre',
        )


class DeclararEmergenciaTest(BaseEmergenciaTest):
    def test_solo_admin_accede_al_panel(self):
        self.client.force_login(self.docente)
        self.assertEqual(
            self.client.get(reverse('administrador:emergencia')).status_code, 403
        )
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse('administrador:emergencia')).status_code, 200
        )

    def test_declarar_bloquea_asistencia_y_notifica_apoderados(self):
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            bloque=BloqueAsistencia.objects.first(),
        )
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('administrador:emergencia_declarar'),
            {
                'tipo_emergencia': EmergenciaPISE.TiposEmergencia.SISMO,
                'descripcion': 'Evacuar a zona segura.',
                'bloquear_asistencia': 'on',
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        emergencia = EmergenciaPISE.objects.get()
        self.assertFalse(emergencia.finalizada)
        self.assertEqual(emergencia.aforo_al_evacuar, 1)
        self.assertTrue(asistencia_bloqueada())
        self.assertTrue(
            BloqueoAsistencia.objects.filter(
                fecha=timezone.localdate(), activo=True
            ).exists()
        )
        self.assertEqual(
            NotificacionApoderado.objects.filter(
                tipo=NotificacionApoderado.Tipos.EMERGENCIA
            ).count(),
            1,
        )
        self.assertTrue(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.EMERGENCIA_INICIO
            ).exists()
        )

    def test_no_se_puede_declarar_dos_emergencias_activas(self):
        declarar_emergencia(
            self.admin, EmergenciaPISE.TiposEmergencia.INCENDIO
        )
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('administrador:emergencia_declarar'),
            {'tipo_emergencia': EmergenciaPISE.TiposEmergencia.SISMO},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(EmergenciaPISE.objects.count(), 1)

    def test_finalizar_libera_la_asistencia_y_avisa_el_cierre(self):
        emergencia = declarar_emergencia(
            self.admin, EmergenciaPISE.TiposEmergencia.FUGA_GAS
        )
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('administrador:emergencia_finalizar', args=[emergencia.pk]),
            {'desbloquear': 'on'},
        )

        self.assertEqual(respuesta.status_code, 302)
        emergencia.refresh_from_db()
        self.assertTrue(emergencia.finalizada)
        self.assertFalse(asistencia_bloqueada())
        self.assertEqual(
            NotificacionApoderado.objects.filter(
                tipo=NotificacionApoderado.Tipos.EMERGENCIA
            ).count(),
            2,
        )


class BloqueoAsistenciaTest(BaseEmergenciaTest):
    def test_recepcion_no_puede_marcar_con_bloqueo_activo(self):
        BloqueoAsistencia.objects.create(
            fecha=timezone.localdate(),
            motivo=BloqueoAsistencia.Motivos.EMERGENCIA,
            creado_por=self.admin,
        )
        self.client.force_login(self.recepcion)

        respuesta = self.client.post(
            reverse('recepcion:registro_asistencia'), {'rut': self.parvulo.rut}
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(Asistencia.objects.exists())

    def test_recepcion_puede_marcar_sin_bloqueo(self):
        self.client.force_login(self.recepcion)

        respuesta = self.client.post(
            reverse('recepcion:registro_asistencia'), {'rut': self.parvulo.rut}
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(Asistencia.objects.exists())

    def test_docente_no_puede_marcar_masivo_con_bloqueo_activo(self):
        BloqueoAsistencia.objects.create(
            fecha=timezone.localdate(),
            motivo=BloqueoAsistencia.Motivos.CIERRE,
            creado_por=self.admin,
        )
        self.client.force_login(self.docente)
        bloque = BloqueAsistencia.objects.first()

        respuesta = self.client.post(
            reverse('docente:mi_sala'),
            {
                'sala': self.sala.pk,
                'bloque': bloque.pk,
                'presentes': [self.parvulo.pk],
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(Asistencia.objects.exists())

    def test_banner_de_emergencia_visible_para_el_docente(self):
        declarar_emergencia(
            self.admin, EmergenciaPISE.TiposEmergencia.SISMO
        )
        self.client.force_login(self.docente)

        respuesta = self.client.get(reverse('docente:mi_sala'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Emergencia activa')
        self.assertContains(respuesta, 'Asistencia bloqueada')

    def test_bloqueo_manual_y_levantamiento_desde_el_panel(self):
        self.client.force_login(self.admin)

        self.client.post(
            reverse('administrador:emergencia_bloquear'),
            {'motivo': BloqueoAsistencia.Motivos.CIERRE, 'detalle': 'Sin agua'},
        )
        self.assertTrue(asistencia_bloqueada())

        self.client.post(reverse('administrador:emergencia_desbloquear'))
        self.assertFalse(asistencia_bloqueada())


class ContactosEmergenciaTest(BaseEmergenciaTest):
    def test_admin_crea_un_contacto_del_directorio(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('administrador:emergencia_contacto_guardar'),
            {
                'tipo': ContactoEmergenciaDirectorio.Tipos.INSTITUCIONAL,
                'nombre': 'Bomberos Peumayén',
                'institucion': 'Bomberos',
                'telefono': '132',
                'activo': 'on',
                'orden': 1,
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        contacto = ContactoEmergenciaDirectorio.objects.get()
        self.assertEqual(contacto.creado_por, self.admin)
        self.assertTrue(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.CONTACTO_EMERGENCIA
            ).exists()
        )

    def test_admin_edita_los_contactos_de_un_parvulo(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse(
                'administrador:emergencia_contacto_parvulo', args=[self.parvulo.pk]
            ),
            {
                'contacto_emergencia_nombre': 'Pedro Gómez',
                'contacto_emergencia_telefono': '+56933333333',
                'contacto_emergencia_parentesco': 'Padre',
                'titular_telefono': '+56944444444',
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.parvulo.refresh_from_db()
        self.apoderado.refresh_from_db()
        self.assertEqual(
            self.parvulo.contacto_emergencia_telefono, '+56933333333'
        )
        self.assertEqual(self.apoderado.telefono_contacto, '+56944444444')

    def test_comunicado_queda_en_la_cola_en_modo_manual(self):
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            bloque=BloqueAsistencia.objects.first(),
        )
        declarar_emergencia(
            self.admin, EmergenciaPISE.TiposEmergencia.SISMO
        )
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('administrador:emergencia_comunicado'),
            {
                'alcance': 'PRESENTES',
                'canal': ComunicacionEmergencia.Canales.WHATSAPP,
                'mensaje': 'Hola {nombre}, estamos en emergencia.',
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        comunicaciones = ComunicacionEmergencia.objects.all()
        self.assertEqual(comunicaciones.count(), 2)
        self.assertTrue(
            all(
                item.estado == ComunicacionEmergencia.Estados.MANUAL
                for item in comunicaciones
            )
        )
        telefonos = {item.destinatario_telefono for item in comunicaciones}
        self.assertEqual(telefonos, {'+56911111111', '+56922222222'})
        mensajes = ' | '.join(item.mensaje for item in comunicaciones)
        self.assertIn('Ana', mensajes)
        self.assertIn('María', mensajes)


class ProcesarComunicacionesTest(BaseEmergenciaTest):
    def test_el_comando_no_falla_sin_proveedor_configurado(self):
        emergencia = declarar_emergencia(
            self.admin, EmergenciaPISE.TiposEmergencia.SISMO
        )
        comunicacion = ComunicacionEmergencia.objects.create(
            emergencia=emergencia,
            destinatario_nombre='Ana Pérez',
            destinatario_telefono='+56911111111',
            canal=ComunicacionEmergencia.Canales.SMS,
            mensaje='Mensaje de prueba',
            estado=ComunicacionEmergencia.Estados.PENDIENTE,
            creado_por=self.admin,
        )
        salida = StringIO()

        call_command('procesar_comunicaciones_emergencia', stdout=salida)

        comunicacion.refresh_from_db()
        self.assertEqual(
            comunicacion.estado, ComunicacionEmergencia.Estados.PENDIENTE
        )
        self.assertIn('modo manual', salida.getvalue())
