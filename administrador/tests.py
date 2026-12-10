import re
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from io import BytesIO
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice
from PIL import Image

from apoderado.models import Apoderado
from docente.models import Asistencia, InformacionImportante, ObservacionPersonal, Parvulo
from recepcion.models import Retiro

from administrador.models import Sala
from openpyxl import Workbook, load_workbook

from . import views as administrador_views
from .models import (
    EventoAuditoria,
    ImportacionUsuarios,
    PeriodoEscolar,
    Usuario,
    periodo_activo,
)
from .services.importacion_usuarios import (
    AUTORIZADOS_HEADERS,
    PARVULOS_HEADERS,
    USUARIOS_HEADERS,
)
from .services.passwords import password_temporal_para_run
from .periodos import SESION_PERIODO_KEY, activar_periodo
from .validators import calcular_dv, formatear_rut


def _foto_png_valida():
    """Genera un PNG mínimo que pase la validación de ImageField."""
    buffer = BytesIO()
    Image.new('RGB', (1, 1), 'white').save(buffer, format='PNG')
    return buffer.getvalue()


class DashboardAdministradorTest(TestCase):
    """El resumen debe mostrar las 10 salas ordenadas con matrícula y asistencia."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin1',
            rut='11111111-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='22222222-2',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56912345678',
        )
        self.parvulo = Parvulo.objects.create(
            rut='33333444-5',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.apoderado,
        )
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            hora_ingreso='09:00',
            estado=Asistencia.EstadosAsistencia.PRESENTE,
        )
        self.client.force_login(self.admin)

    def test_el_resumen_de_salas_incluye_matricula_y_presentes(self):
        respuesta = self.client.get(reverse('administrador:dashboard'))

        self.assertEqual(respuesta.status_code, 200)
        salas = {
            (sala['nivel'], sala['sala']): sala
            for sala in respuesta.context['salas']
        }
        self.assertEqual(len(salas), len(Usuario.Salas.choices))
        clave = (Parvulo.Niveles.NIVEL_MEDIO, Usuario.Salas.SALA_3)
        self.assertEqual(salas[clave]['matriculados_count'], 1)
        self.assertEqual(salas[clave]['presentes_count'], 1)

    def test_listado_de_parvulos_filtra_por_nivel_y_sala(self):
        respuesta = self.client.get(
            reverse('administrador:parvulos'),
            {'nivel': Parvulo.Niveles.NIVEL_MEDIO, 'sala': Usuario.Salas.SALA_3},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(list(respuesta.context['parvulos']), [self.parvulo])
        self.assertEqual(respuesta.context['sala_seleccionada'], Usuario.Salas.SALA_3)

        otra_sala = self.client.get(
            reverse('administrador:parvulos'),
            {'nivel': Parvulo.Niveles.NIVEL_MEDIO, 'sala': Usuario.Salas.SALA_4},
        )
        self.assertEqual(list(otra_sala.context['parvulos']), [])


class MenuAdministradorTest(TestCase):
    """El menú separa docentes, apoderados, párvulos y chat."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-menu',
            rut='70000001-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)

    def test_las_vistas_del_menu_responden(self):
        for nombre in (
            'administrador:chat',
            'administrador:docentes',
            'administrador:apoderados',
            'administrador:parvulos',
        ):
            with self.subTest(nombre=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)

    def test_el_chat_no_aparece_debajo_del_dashboard(self):
        respuesta = self.client.get(reverse('administrador:dashboard'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse('administrador:chat'))
        self.assertNotContains(respuesta, 'id="chat-docente"')

    def test_el_inbox_incluye_el_aviso_global_y_no_admite_adjuntos(self):
        respuesta = self.client.get(reverse('administrador:chat'))

        self.assertContains(respuesta, reverse('administrador:aviso_global'))
        self.assertContains(respuesta, 'Aviso global')
        self.assertNotContains(respuesta, 'type="file"')


class ApoderadosAdministradorTest(TestCase):
    """El listado distingue titulares de autorizados y sus relaciones."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-apoderados',
            rut='70000002-2',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        titular_usuario = Usuario.objects.create_user(
            username='titular-admin',
            rut='70000003-3',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=titular_usuario,
            rut='70000003-3',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        autorizado_usuario = Usuario.objects.create_user(
            username='autorizado-admin',
            rut='70000004-4',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.autorizado = Apoderado.objects.create(
            usuario=autorizado_usuario,
            rut='70000004-4',
            nombres='Renata',
            apellidos='Soto',
            telefono_contacto='+56922222222',
            es_titular=False,
        )
        self.parvulo = Parvulo.objects.create(
            rut='70000005-5',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.titular,
        )
        self.parvulo.terceros_autorizados.add(self.autorizado)
        self.client.force_login(self.admin)

    def test_titulares_y_autorizados_aparecen_en_bloques_distintos(self):
        respuesta = self.client.get(reverse('administrador:apoderados'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([fila['perfil'] for fila in respuesta.context['titulares']], [self.titular])
        self.assertEqual([fila['perfil'] for fila in respuesta.context['autorizados']], [self.autorizado])
        self.assertContains(respuesta, 'Puede retirar')
        self.assertContains(respuesta, 'Autorizado por')

    def test_filtro_por_tipo_separa_los_bloques(self):
        respuesta = self.client.get(reverse('administrador:apoderados'), {'tipo': 'autorizado'})

        self.assertEqual(respuesta.context['titulares'], [])
        self.assertEqual([fila['perfil'] for fila in respuesta.context['autorizados']], [self.autorizado])


class CrearAutorizadoAdminTest(TestCase):
    """El admin puede registrar apoderados no titulares desde el panel."""

    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        ajustes = self.settings(MEDIA_ROOT=self.media_root)
        ajustes.enable()
        self.addCleanup(ajustes.disable)

        self.admin = Usuario.objects.create_user(
            username='admin-crear',
            rut='70000006-6',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)

    def test_crea_un_apoderado_no_titular(self):
        rut = formatear_rut(f'94000099{calcular_dv("94000099")}')
        respuesta = self.client.post(reverse('administrador:usuario_crear'), {
            'rut': rut,
            'first_name': 'Renata',
            'last_name': 'Autori',
            'email': 'renata@correo.cl',
            'telefono': '+56933333333',
            'rol': Usuario.Roles.APODERADO,
            'foto_apoderado': SimpleUploadedFile(
                'autorizado.png', _foto_png_valida(), content_type='image/png'
            ),
            'password1': 'ClaveSegura123!',
            'password2': 'ClaveSegura123!',
            'origen': 'apoderados',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, reverse('administrador:apoderados'))
        perfil = Apoderado.objects.get(rut=rut)
        self.assertFalse(perfil.es_titular)


class PeriodoEscolarTest(TestCase):
    """Multianualidad: cuatro períodos semestrales y backfill al activo."""

    def test_existen_cuatro_periodos_y_2026_2_esta_activo(self):
        """La siembra crea 2026/2027 con dos semestres cada uno."""
        periodos = PeriodoEscolar.objects.order_by('anio', 'semestre')
        self.assertEqual(
            [(p.anio, p.semestre) for p in periodos],
            [(2026, 1), (2026, 2), (2027, 1), (2027, 2)],
        )
        activos = periodos.filter(activo=True)
        self.assertEqual([(p.anio, p.semestre) for p in activos], [(2026, 2)])
        self.assertEqual(activos.get().etiqueta, '2026 · 2° semestre')

    def test_no_se_puede_repetir_anio_y_semestre(self):
        """La restricción de unicidad impide duplicar un período."""
        with self.assertRaises(IntegrityError):
            PeriodoEscolar.objects.create(
                anio=2026,
                semestre=2,
                fecha_inicio=date(2026, 7, 1),
                fecha_fin=date(2026, 12, 31),
            )

    def test_nuevos_registros_heredan_el_periodo_activo(self):
        """Los registros creados sin período explícito quedan en 2026-2."""
        titular = Apoderado.objects.create(
            rut='44445555-5',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        parvulo = Parvulo.objects.create(
            rut='55556666-6',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            apoderado_titular=titular,
        )
        asistencia = Asistencia.objects.create(parvulo=parvulo)

        self.assertIsNotNone(asistencia.periodo)
        self.assertTrue(asistencia.periodo.activo)
        self.assertEqual(asistencia.periodo.anio, 2026)
        self.assertEqual(asistencia.periodo.semestre, 2)


class SeleccionDePeriodoTest(TestCase):
    """El selector es dinámico, viaja por GET y se recuerda en la sesión."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin_periodos',
            rut='66667777-7',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)
        self.activo = periodo_activo()
        self.url = reverse('administrador:dashboard')

    def test_el_selector_muestra_todos_los_periodos_de_la_base(self):
        """Un período creado por el admin aparece sin tocar el código."""
        nuevo = PeriodoEscolar.objects.create(
            anio=2028,
            semestre=1,
            fecha_inicio=date(2028, 1, 1),
            fecha_fin=date(2028, 6, 30),
        )

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            [p.pk for p in respuesta.context['periodos_disponibles']],
            [self.historico.pk, self.activo.pk,
             PeriodoEscolar.objects.get(anio=2027, semestre=1).pk,
             PeriodoEscolar.objects.get(anio=2027, semestre=2).pk,
             nuevo.pk],
        )
        self.assertEqual(respuesta.context['periodo_actual'].pk, self.activo.pk)
        self.assertContains(respuesta, '2028 · 1° semestre')
        self.assertContains(respuesta, 'id="periodoSelector"')

    def test_el_periodo_elegido_por_get_se_guarda_en_la_sesion(self):
        """La elección persiste al navegar y avisa que se consulta el pasado."""
        respuesta = self.client.get(self.url, {'periodo': self.historico.pk})

        self.assertEqual(respuesta.context['periodo_actual'].pk, self.historico.pk)
        self.assertEqual(self.client.session[SESION_PERIODO_KEY], self.historico.pk)
        self.assertContains(respuesta, 'Estás revisando')

        siguiente = self.client.get(self.url)
        self.assertEqual(siguiente.context['periodo_actual'].pk, self.historico.pk)

    def test_un_periodo_inexistente_cae_al_activo_y_limpia_la_sesion(self):
        """Un ID inválido no rompe la vista: se vuelve al período activo."""
        respuesta = self.client.get(self.url, {'periodo': 999999})

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context['periodo_actual'].pk, self.activo.pk)
        self.assertNotIn(SESION_PERIODO_KEY, self.client.session)


class GestionDePeriodosTest(TestCase):
    """Alta, activación y validación de solapes de períodos escolares."""

    def setUp(self):
        self.activo = periodo_activo()
        self.nuevo = PeriodoEscolar.objects.create(
            anio=2028,
            semestre=1,
            fecha_inicio=date(2028, 1, 1),
            fecha_fin=date(2028, 6, 30),
        )

    def test_activar_periodo_deja_un_solo_activo(self):
        """La activación conmuta el período anterior automáticamente."""
        activar_periodo(self.nuevo)

        activos = list(PeriodoEscolar.objects.filter(activo=True))
        self.assertEqual([p.pk for p in activos], [self.nuevo.pk])
        self.assertEqual(periodo_activo().pk, self.nuevo.pk)
        self.assertFalse(PeriodoEscolar.objects.get(pk=self.activo.pk).activo)

    def test_la_accion_del_admin_activa_un_periodo(self):
        """La acción 'Activar período' está disponible en el admin de Django."""
        admin = Usuario.objects.create_user(
            username='root_periodos',
            rut='77778888-8',
            password='ClaveSegura123!',
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(admin)

        respuesta = self.client.post(
            reverse('admin:administrador_periodoescolar_changelist'),
            {
                'action': 'activar_periodos',
                '_selected_action': [str(self.nuevo.pk)],
            },
            follow=True,
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(PeriodoEscolar.objects.get(pk=self.nuevo.pk).activo)
        self.assertEqual(PeriodoEscolar.objects.filter(activo=True).count(), 1)

    def test_la_validacion_rechaza_fechas_invertidas(self):
        """El fin no puede ser anterior al inicio."""
        periodo = PeriodoEscolar(
            anio=2029,
            semestre=1,
            fecha_inicio=date(2029, 6, 30),
            fecha_fin=date(2029, 1, 1),
        )

        with self.assertRaises(ValidationError) as error:
            periodo.full_clean()

        self.assertIn('fecha_fin', error.exception.message_dict)

    def test_la_validacion_rechaza_periodos_solapados(self):
        """Un período nuevo no puede traslaparse con 2027-2."""
        periodo = PeriodoEscolar(
            anio=2028,
            semestre=2,
            fecha_inicio=date(2027, 12, 1),
            fecha_fin=date(2028, 3, 31),
        )

        with self.assertRaises(ValidationError) as error:
            periodo.full_clean()

        self.assertIn('traslapan', str(error.exception))


class DashboardPorPeriodoTest(TestCase):
    """El KPI de hoy se mantiene real; el resumen de salas sí cambia por período."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin_filtro',
            rut='88889999-9',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        titular = Apoderado.objects.create(
            rut='99990000-0',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56913345678',
        )
        parvulo = Parvulo.objects.create(
            rut='10101010-1',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=titular,
        )
        Asistencia.objects.create(
            parvulo=parvulo,
            fecha=timezone.localdate(),
            hora_ingreso='09:00',
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            periodo=PeriodoEscolar.objects.get(anio=2026, semestre=1),
        )
        self.client.force_login(self.admin)

    def _presentes_sala_3(self, respuesta):
        return next(
            sala['presentes_count']
            for sala in respuesta.context['salas']
            if sala['sala'] == Usuario.Salas.SALA_3
        )

    def test_el_resumen_de_salas_cambia_segun_el_periodo_elegido(self):
        """La asistencia de hoy en 2026-1 no se mezcla con la de 2026-2."""
        historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)
        activo = periodo_activo()

        pasado = self.client.get(
            reverse('administrador:dashboard'), {'periodo': historico.pk}
        )
        presente = self.client.get(
            reverse('administrador:dashboard'), {'periodo': activo.pk}
        )

        self.assertEqual(self._presentes_sala_3(pasado), 1)
        self.assertEqual(self._presentes_sala_3(presente), 0)
        # El KPI "Asistencia Hoy" sigue usando la fecha real, sin filtro de período.
        self.assertEqual(pasado.context['asistencia_hoy'], 100)
        self.assertEqual(presente.context['asistencia_hoy'], 100)


class PanelDePeriodosTest(TestCase):
    """La vista propia de períodos permite visualizar estado y volumen de datos."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin_panel_periodos',
            rut='12121212-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)
        self.url = reverse('administrador:periodos')
        self.vigente = periodo_activo()
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)

    def test_el_panel_muestra_catalogo_estado_y_acceso_al_admin(self):
        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context['periodos']), 4)
        estados = {periodo.pk: periodo.estado for periodo in respuesta.context['periodos']}
        self.assertEqual(estados[self.vigente.pk], 'Activo')
        self.assertEqual(estados[self.historico.pk], 'Histórico')
        self.assertEqual(respuesta.context['total_periodos'], 4)
        self.assertGreaterEqual(respuesta.context['periodos_futuros'], 1)
        self.assertContains(respuesta, self.vigente.etiqueta)
        self.assertContains(respuesta, 'Nuevo período')
        self.assertContains(respuesta, reverse('admin:administrador_periodoescolar_add'))

    def test_el_panel_cuenta_los_registros_de_cada_periodo(self):
        titular = Apoderado.objects.create(
            rut='13131313-2',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        parvulo = Parvulo.objects.create(
            rut='14141414-3',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            apoderado_titular=titular,
        )
        Asistencia.objects.create(
            parvulo=parvulo,
            fecha=timezone.localdate(),
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            periodo=self.vigente,
        )

        respuesta = self.client.get(self.url)
        fila = next(
            periodo for periodo in respuesta.context['periodos']
            if periodo.pk == self.vigente.pk
        )

        self.assertEqual(fila.asistencias_count, 1)
        self.assertEqual(fila.retiros_count, 0)


class ActivacionDesdePanelTest(TestCase):
    """La activación desde la app es solo por POST y deja un único período activo."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin_activar_panel',
            rut='15151515-4',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)
        self.vigente = periodo_activo()
        self.nuevo = PeriodoEscolar.objects.create(
            anio=2028,
            semestre=1,
            fecha_inicio=date(2028, 1, 1),
            fecha_fin=date(2028, 6, 30),
        )
        self.url = reverse('administrador:periodo_activar', args=[self.nuevo.pk])

    def test_el_post_activa_el_periodo_y_desactiva_el_anterior(self):
        respuesta = self.client.post(self.url)

        self.assertRedirects(respuesta, reverse('administrador:periodos'))
        self.assertTrue(PeriodoEscolar.objects.get(pk=self.nuevo.pk).activo)
        self.assertFalse(PeriodoEscolar.objects.get(pk=self.vigente.pk).activo)
        self.assertEqual(PeriodoEscolar.objects.filter(activo=True).count(), 1)

    def test_un_get_no_puede_cambiar_el_periodo_activo(self):
        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 405)
        self.assertFalse(PeriodoEscolar.objects.get(pk=self.nuevo.pk).activo)
        self.assertEqual(periodo_activo().pk, self.vigente.pk)


class EstiloDelModuloAdministradorTest(TestCase):
    """El módulo admin comparte una rejilla ejecutiva y una navegación sin duplicados."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin_estilo',
            rut='16161616-5',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)

    def test_el_dashboard_es_una_rejilla_analitica(self):
        respuesta = self.client.get(reverse('administrador:dashboard'))

        self.assertContains(respuesta, 'admin-page-head')
        self.assertContains(respuesta, 'admin-kpi')
        self.assertContains(respuesta, 'admin-meter')
        self.assertContains(respuesta, 'Operación por sala')
        self.assertContains(respuesta, 'Asistencia hoy')

    def test_la_navegacion_admin_no_repite_accesos_ni_muestra_filtros_de_nivel(self):
        respuesta = self.client.get(reverse('administrador:dashboard'))
        html = respuesta.content.decode()

        self.assertIn('nav-section-label', html)
        self.assertIn('Auditoría', html)
        self.assertNotIn('Mi Panel', html)
        sidebar = html.split('<ul class="nav nav-pills flex-column mb-auto">')[1].split('</ul>')[0]
        self.assertNotIn('?nivel=', sidebar)
        self.assertEqual(html.count(reverse('administrador:periodos')), 1)

    def test_las_vistas_del_modulo_comparten_la_misma_base_visual(self):
        for nombre in (
            'administrador:docentes',
            'administrador:apoderados',
            'administrador:parvulos',
            'administrador:usuarios',
            'administrador:chat',
            'administrador:periodos',
            'administrador:usuario_crear',
            'administrador:parvulo_crear',
        ):
            with self.subTest(nombre=nombre):
                respuesta = self.client.get(reverse(nombre))
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, 'admin-page-head')


class KpisDelDashboardTest(TestCase):
    """E2: los nuevos KPIs respetan el período sin alterar 'Asistencia hoy'."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin_kpis',
            rut='17171717-6',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            rut='18181818-7',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.autorizado = Apoderado.objects.create(
            rut='19191919-8',
            nombres='Renata',
            apellidos='Soto',
            telefono_contacto='+56922222222',
            es_titular=False,
        )
        self.parvulo = Parvulo.objects.create(
            rut='20202020-9',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.titular,
        )
        self.activo = periodo_activo()
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)

        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            periodo=self.activo,
        )
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=date(2026, 3, 10),
            estado=Asistencia.EstadosAsistencia.AUSENTE,
            periodo=self.historico,
        )
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=date(2026, 4, 10),
            estado=Asistencia.EstadosAsistencia.JUSTIFICADO,
            periodo=self.historico,
        )

        for apoderado, periodo in (
            (self.titular, self.activo),
            (self.autorizado, self.activo),
            (self.titular, self.historico),
        ):
            Retiro.objects.create(
                parvulo=self.parvulo,
                retirado_por=apoderado,
                recepcionista=self.admin,
                firma_digital='firmas/prueba.png',
                hash_firma='abc',
                periodo=periodo,
            )

        InformacionImportante.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.titular,
            fecha=timezone.localdate(),
            asunto='Vacunas',
            descripcion='Esquema al día.',
            periodo=self.activo,
        )
        InformacionImportante.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.titular,
            fecha=timezone.localdate(),
            asunto='Contacto',
            descripcion='Teléfono actualizado.',
            periodo=self.activo,
        )
        InformacionImportante.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.titular,
            fecha=date(2026, 3, 11),
            asunto='Alergias',
            descripcion='Sin cambios.',
            periodo=self.historico,
        )
        self.client.force_login(self.admin)

    def _dashboard(self, periodo):
        return self.client.get(
            reverse('administrador:dashboard'), {'periodo': periodo.pk}
        )

    def test_los_retiros_se_separan_entre_titulares_y_autorizados(self):
        respuesta = self._dashboard(self.activo)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.context['retiros_kpi'],
            {
                'total': 2,
                'titulares': 1,
                'autorizados': 1,
                'porcentaje_titulares': 50,
            },
        )
        self.assertContains(respuesta, 'Retiros del período')

    def test_la_tasa_de_asistencia_usa_parvulos_unicos(self):
        actual = self._dashboard(self.activo)
        pasado = self._dashboard(self.historico)
        sin_datos = self._dashboard(
            PeriodoEscolar.objects.get(anio=2027, semestre=1)
        )

        self.assertEqual(
            actual.context['asistencia_periodo_kpi'],
            {
                'total': 1,
                'presentes': 1,
                'ausentes': 0,
                'justificados': 0,
                'porcentaje': 100,
            },
        )
        self.assertEqual(
            pasado.context['asistencia_periodo_kpi'],
            {
                'total': 1,
                'presentes': 0,
                'ausentes': 0,
                'justificados': 1,
                'porcentaje': 0,
            },
        )
        self.assertEqual(sin_datos.context['asistencia_periodo_kpi']['porcentaje'], 0)

    def test_la_informacion_importante_respeta_el_periodo(self):
        self.assertEqual(self._dashboard(self.activo).context['informacion_kpi'], 2)
        self.assertEqual(self._dashboard(self.historico).context['informacion_kpi'], 1)

    def test_los_kpis_cambian_con_el_periodo_pero_asistencia_hoy_no(self):
        actual = self._dashboard(self.activo)
        pasado = self._dashboard(self.historico)

        self.assertEqual(actual.context['retiros_kpi']['total'], 2)
        self.assertEqual(pasado.context['retiros_kpi']['total'], 1)
        self.assertEqual(pasado.context['asistencia_periodo_kpi']['total'], 1)
        self.assertEqual(actual.context['asistencia_hoy'], 100)
        self.assertEqual(pasado.context['asistencia_hoy'], 100)


class PromocionParvulosTest(TestCase):
    """E4-A: promoción administrativa, egreso y congelamiento del histórico."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-promocion',
            rut='30303030-3',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.docente = Usuario.objects.create_user(
            username='docente-promocion',
            rut='31313131-4',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            rut='32323232-5',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.parvulo = Parvulo.objects.create(
            rut='33333333-6',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.titular,
        )
        self.egresado = Parvulo.objects.create(
            rut='34343434-7',
            nombre='Sofía',
            apellido='López',
            fecha_nacimiento=date(2020, 6, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.titular,
            activo=False,
        )
        self.activo = periodo_activo()
        self.asistencia = Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            sala=Usuario.Salas.SALA_3,
            periodo=self.activo,
        )
        self.retiro = Retiro.objects.create(
            parvulo=self.parvulo,
            retirado_por=self.titular,
            recepcionista=self.admin,
            firma_digital='firmas/prueba.png',
            sala=Usuario.Salas.SALA_3,
            periodo=self.activo,
        )
        self.observacion = ObservacionPersonal.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.docente,
            fecha=timezone.localdate(),
            gravedad=ObservacionPersonal.Gravedades.BAJA,
            descripcion='Registro anterior a la promoción.',
            sala=Usuario.Salas.SALA_3,
            periodo=self.activo,
        )
        self.url = reverse('administrador:promocion')

    def test_solo_administracion_puede_promover(self):
        self.client.force_login(self.docente)
        self.assertEqual(self.client.get(self.url).status_code, 403)

        self.client.force_login(self.admin)
        respuesta = self.client.get(self.url, {'sala': Usuario.Salas.SALA_3})

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context['filas']), 1)
        self.assertEqual(respuesta.context['filas'][0]['parvulo'], self.parvulo)
        self.assertEqual(respuesta.context['filas'][0]['sugerido'], '4')

    def test_la_promocion_actualiza_sala_y_nivel_y_deja_auditoria(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(self.url, {
            'sala': Usuario.Salas.SALA_3,
            f'destino_{self.parvulo.pk}': '4',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.parvulo.refresh_from_db()
        self.assertEqual(self.parvulo.sala_id, '4')
        self.assertEqual(self.parvulo.sala_nivel, Parvulo.Niveles.NIVEL_MEDIO)
        self.assertTrue(self.parvulo.activo)
        self.assertTrue(EventoAuditoria.objects.filter(
            accion=EventoAuditoria.Acciones.PROMOCION_PARVULOS,
            parvulo=self.parvulo,
        ).exists())

    def test_el_administrador_puede_corregir_el_destino_sugerido(self):
        self.client.force_login(self.admin)

        self.client.post(self.url, {
            'sala': Usuario.Salas.SALA_3,
            f'destino_{self.parvulo.pk}': '7',
        })

        self.parvulo.refresh_from_db()
        self.assertEqual(self.parvulo.sala_id, '7')
        self.assertEqual(self.parvulo.sala_nivel, Parvulo.Niveles.TRANSICION)

    def test_el_egreso_marca_inactivo_y_conserva_la_ultima_sala(self):
        self.client.force_login(self.admin)

        respuesta = self.client.post(self.url, {
            'sala': Usuario.Salas.SALA_3,
            f'destino_{self.parvulo.pk}': 'EGRESO',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.parvulo.refresh_from_db()
        self.assertFalse(self.parvulo.activo)
        self.assertEqual(self.parvulo.sala_id, Usuario.Salas.SALA_3)

    def test_el_historico_no_cambia_cuando_el_parvulo_se_promueve(self):
        self.client.force_login(self.admin)

        self.client.post(self.url, {
            'sala': Usuario.Salas.SALA_3,
            f'destino_{self.parvulo.pk}': '4',
        })

        self.asistencia.refresh_from_db()
        self.retiro.refresh_from_db()
        self.observacion.refresh_from_db()
        for registro in (self.asistencia, self.retiro, self.observacion):
            self.assertEqual(registro.sala, Usuario.Salas.SALA_3)
            self.assertEqual(registro.sala_historica, 'Sala 3 · Nivel Medio')
        self.assertFalse(Asistencia.objects.filter(sala='4').exists())
        self.assertFalse(Retiro.objects.filter(sala='4').exists())
        self.assertFalse(ObservacionPersonal.objects.filter(sala='4').exists())


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class RecuperacionDeClaveTest(TestCase):
    """Correo transaccional, token, política de clave y auditoría."""

    def setUp(self):
        cache.clear()
        self.usuario = Usuario.objects.create_user(
            username='70000001-1',
            rut='70000001-1',
            rol=Usuario.Roles.APODERADO,
            email='recuperacion@ejemplo.cl',
            password='ClaveOriginal123!',
        )

    def _enlace_de_correo(self):
        cuerpo = mail.outbox[0].body
        coincidencia = re.search(r'/password-reset/([^/]+)/([^/\s]+)', cuerpo)
        self.assertIsNotNone(coincidencia)
        return coincidencia.group(1), coincidencia.group(2)

    def test_envia_correo_y_cambia_la_clave_con_auditoria(self):
        respuesta = self.client.post(
            reverse('administrador:password_reset'), {'email': self.usuario.email}
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        uid, token = self._enlace_de_correo()

        respuesta = self.client.post(
            reverse('administrador:password_reset_confirm', args=[uid, token]),
            {'new_password1': 'NuevaClave456!', 'new_password2': 'NuevaClave456!'},
        )
        self.assertEqual(respuesta.status_code, 302)
        # Django redirige primero a la URL sin el token (set-password/).
        respuesta = self.client.post(
            respuesta.url,
            {'new_password1': 'NuevaClave456!', 'new_password2': 'NuevaClave456!'},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('NuevaClave456!'))
        self.assertTrue(
            EventoAuditoria.objects.filter(
                usuario=self.usuario,
                accion=EventoAuditoria.Acciones.PASSWORD_RESET,
            ).exists()
        )

    def test_busqueda_por_rut_tambien_envia_el_correo(self):
        respuesta = self.client.post(
            reverse('administrador:password_reset'), {'email': self.usuario.rut}
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)

    def test_usuario_inactivo_no_recibe_el_correo(self):
        self.usuario.is_active = False
        self.usuario.save(update_fields=['is_active'])
        self.client.post(
            reverse('administrador:password_reset'), {'email': self.usuario.email}
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_clave_debil_es_rechazada(self):
        self.client.post(
            reverse('administrador:password_reset'), {'email': self.usuario.email}
        )
        uid, token = self._enlace_de_correo()
        primera = self.client.post(
            reverse('administrador:password_reset_confirm', args=[uid, token]),
            {'new_password1': '123456', 'new_password2': '123456'},
        )
        respuesta = self.client.post(
            primera.url,
            {'new_password1': '123456', 'new_password2': '123456'},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('ClaveOriginal123!'))

    def test_throttle_evita_envios_repetidos(self):
        url = reverse('administrador:password_reset')
        for _ in range(7):
            self.client.post(url, {'email': self.usuario.email})
        self.assertEqual(len(mail.outbox), 5)


@override_settings(HABILITAR_2FA=True)
class SegundoFactorTest(TestCase):
    """Enrolamiento opcional, challenge de login y códigos de respaldo."""

    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            username='80000001-1',
            rut='80000001-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )

    def _codigo(self, dispositivo):
        valor = totp(
            dispositivo.bin_key,
            step=dispositivo.step,
            t0=dispositivo.t0,
            digits=dispositivo.digits,
        )
        return f'{valor:06d}'

    def _activar_totp(self):
        dispositivo = TOTPDevice.objects.create(
            user=self.usuario, name='GESPARVU', confirmed=True
        )
        return dispositivo

    def test_usuario_sin_segundo_factor_entra_como_siempre(self):
        respuesta = self.client.post(
            reverse('administrador:login'),
            {'username': self.usuario.rut, 'password': 'ClaveSegura123!'},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta.url, reverse('administrador:dashboard'))
        self.assertNotIn('dos_factores_pendiente', self.client.session)

    def test_login_con_segundo_factor_queda_pendiente_y_bloquea_el_panel(self):
        self._activar_totp()
        respuesta = self.client.post(
            reverse('administrador:login'),
            {'username': self.usuario.rut, 'password': 'ClaveSegura123!'},
        )
        self.assertEqual(respuesta.url, reverse('administrador:verificar_2fa'))
        self.assertIn('dos_factores_pendiente', self.client.session)
        self.assertEqual(
            self.client.get(reverse('administrador:dashboard')).status_code, 302
        )
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_codigo_totp_valido_completa_el_login(self):
        dispositivo = self._activar_totp()
        self.client.post(
            reverse('administrador:login'),
            {'username': self.usuario.rut, 'password': 'ClaveSegura123!'},
        )
        respuesta = self.client.post(
            reverse('administrador:verificar_2fa'),
            {'codigo': self._codigo(dispositivo)},
        )
        self.assertEqual(respuesta.url, reverse('administrador:dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.usuario.pk)
        self.assertNotIn('dos_factores_pendiente', self.client.session)
        self.assertTrue(
            EventoAuditoria.objects.filter(
                usuario=self.usuario,
                accion=EventoAuditoria.Acciones.LOGIN,
                detalle__contains='segundo factor',
            ).exists()
        )

    def test_codigo_erroneo_no_autentica_y_deja_la_sesion_pendiente(self):
        self._activar_totp()
        self.client.post(
            reverse('administrador:login'),
            {'username': self.usuario.rut, 'password': 'ClaveSegura123!'},
        )
        respuesta = self.client.post(
            reverse('administrador:verificar_2fa'), {'codigo': '000000'}
        )
        # '000000' podría coincidir por casualidad; garantizamos que no.
        if getattr(respuesta, 'url', None) == reverse('administrador:dashboard'):
            respuesta = self.client.post(
                reverse('administrador:verificar_2fa'), {'codigo': '999999'}
            )
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertIn('dos_factores_pendiente', self.client.session)
        self.assertTrue(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.DOS_FACTORES_FALLIDO
            ).exists()
        )

    def test_codigo_de_respaldo_es_de_un_solo_uso(self):
        self._activar_totp()
        respaldo = StaticDevice.objects.create(user=self.usuario, name='Respaldo')
        StaticToken.objects.create(device=respaldo, token='ABCD1234EF')

        for intento in range(2):
            self.client.post(
                reverse('administrador:login'),
                {'username': self.usuario.rut, 'password': 'ClaveSegura123!'},
            )
            respuesta = self.client.post(
                reverse('administrador:verificar_2fa'), {'codigo': 'ABCD1234EF'}
            )
            if intento == 0:
                self.assertEqual(respuesta.url, reverse('administrador:dashboard'))
                self.client.logout()
            else:
                self.assertNotIn('_auth_user_id', self.client.session)
                self.assertNotEqual(
                    getattr(respuesta, 'url', None),
                    reverse('administrador:dashboard'),
                )

    def test_limite_de_intentos_cierra_la_sesion_pendiente(self):
        self._activar_totp()
        self.client.post(
            reverse('administrador:login'),
            {'username': self.usuario.rut, 'password': 'ClaveSegura123!'},
        )
        for _ in range(5):
            self.client.post(
                reverse('administrador:verificar_2fa'), {'codigo': '000000'}
            )
        self.assertNotIn('dos_factores_pendiente', self.client.session)

    def test_activacion_muestra_qr_y_entrega_ocho_respaldos(self):
        self.client.force_login(self.usuario)
        url = reverse('administrador:seguridad_2fa')
        self.client.post(url, {'accion': 'generar'})
        respuesta = self.client.get(url)
        self.assertContains(respuesta, 'data:image/png;base64,')

        dispositivo = TOTPDevice.objects.get(user=self.usuario)
        respuesta = self.client.post(
            url, {'accion': 'confirmar', 'codigo': self._codigo(dispositivo)}
        )
        self.assertEqual(respuesta.status_code, 302)
        dispositivo.refresh_from_db()
        self.assertTrue(dispositivo.confirmed)
        self.assertEqual(StaticToken.objects.filter(device__user=self.usuario).count(), 8)
        self.assertTrue(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.DOS_FACTORES_ACTIVAR
            ).exists()
        )
        respuesta = self.client.get(url)
        self.assertEqual(len(respuesta.context['codigos']), 8)

    def test_desactivar_exige_contrasena_y_codigo(self):
        dispositivo = self._activar_totp()
        self.client.force_login(self.usuario)
        url = reverse('administrador:seguridad_2fa')

        self.client.post(url, {
            'accion': 'desactivar',
            'password': 'incorrecta',
            'codigo': self._codigo(dispositivo),
        })
        self.assertTrue(TOTPDevice.objects.filter(user=self.usuario).exists())

        self.client.post(url, {
            'accion': 'desactivar',
            'password': 'ClaveSegura123!',
            'codigo': self._codigo(dispositivo),
        })
        self.assertFalse(TOTPDevice.objects.filter(user=self.usuario).exists())
        self.assertTrue(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.DOS_FACTORES_DESACTIVAR
            ).exists()
        )


class SegundoFactorDesactivadoTest(TestCase):
    """Con HABILITAR_2FA apagado no se pide ni se muestra el segundo factor."""

    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            username='80000002-2',
            rut='80000002-2',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        # Aunque exista un dispositivo confirmado, el flag manda.
        TOTPDevice.objects.create(
            user=self.usuario, name='GESPARVU', confirmed=True
        )

    def test_login_no_pide_2fa_aunque_exista_dispositivo(self):
        respuesta = self.client.post(
            reverse('administrador:login'),
            {'username': self.usuario.rut, 'password': 'ClaveSegura123!'},
        )
        self.assertEqual(respuesta.url, reverse('administrador:dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.usuario.pk)
        self.assertNotIn('dos_factores_pendiente', self.client.session)

    def test_verificar_2fa_redirige_al_login(self):
        respuesta = self.client.get(reverse('administrador:verificar_2fa'))
        self.assertEqual(respuesta.url, reverse('administrador:login'))

    def test_seguridad_2fa_redirige_al_dashboard(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse('administrador:seguridad_2fa'))
        self.assertEqual(respuesta.url, reverse('administrador:dashboard'))

    def test_menu_no_muestra_seguridad_2fa(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.get(reverse('administrador:dashboard'))
        self.assertNotContains(respuesta, 'Seguridad (2FA)')
        self.assertNotContains(respuesta, reverse('administrador:seguridad_2fa'))


class AuditoriaAmigableTest(TestCase):
    """Bitácora propia: semanas fijas, 50 filas, lenguaje claro e impresión."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-auditoria',
            rut='90000001-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.docente = Usuario.objects.create_user(
            username='docente-auditoria',
            rut='90000002-2',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.recepcion = Usuario.objects.create_user(
            username='recepcion-auditoria',
            rut='90000003-3',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        self.apoderado = Usuario.objects.create_user(
            username='apoderado-auditoria',
            rut='90000004-4',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.url = reverse('administrador:auditoria')
        self.client.force_login(self.admin)

    def _crear_evento(self, accion, detalle='Acción de prueba', cuando=None):
        evento = EventoAuditoria.objects.create(
            usuario=self.admin,
            accion=accion,
            detalle=detalle,
        )
        if cuando is not None:
            EventoAuditoria.objects.filter(pk=evento.pk).update(fecha_hora=cuando)
        return evento

    def _momento(self, dia):
        return timezone.make_aware(
            datetime.combine(dia, time(12, 0)), timezone.get_current_timezone()
        )

    def test_solo_administracion_puede_consultar_la_bitacora(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

        for usuario in (self.docente, self.recepcion, self.apoderado):
            with self.subTest(usuario=usuario.username):
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_el_menu_lleva_a_la_vista_propia_y_no_al_admin_crudo(self):
        respuesta = self.client.get(reverse('administrador:dashboard'))
        html = respuesta.content.decode()

        self.assertIn(reverse('administrador:auditoria'), html)
        self.assertNotIn(
            reverse('admin:administrador_eventoauditoria_changelist'), html
        )

    def test_por_defecto_muestra_la_semana_en_curso_y_etiqueta_el_rango(self):
        hoy = timezone.localdate()
        self._crear_evento(EventoAuditoria.Acciones.LOGIN, cuando=self._momento(hoy))
        otra_semana = 8 if administrador_views._semana_del_mes(hoy) == 1 else 1
        self._crear_evento(
            EventoAuditoria.Acciones.QR_RECHAZADO,
            cuando=self._momento(date(hoy.year, hoy.month, otra_semana)),
        )

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.context['semana_seleccionada'],
            administrador_views._semana_del_mes(hoy),
        )
        self.assertEqual(len(respuesta.context['eventos']), 1)
        self.assertContains(respuesta, 'Semana')
        self.assertContains(respuesta, 'audit-scroll')

    def test_ver_todo_el_mes_agrupa_ambas_semanas(self):
        hoy = timezone.localdate()
        self._crear_evento(EventoAuditoria.Acciones.LOGIN, cuando=self._momento(hoy))
        otra_semana = 8 if administrador_views._semana_del_mes(hoy) == 1 else 1
        self._crear_evento(
            EventoAuditoria.Acciones.QR_RECHAZADO,
            cuando=self._momento(date(hoy.year, hoy.month, otra_semana)),
        )

        respuesta = self.client.get(self.url, {'semana': 'todo'})

        self.assertEqual(respuesta.context['semana_seleccionada'], 0)
        self.assertEqual(len(respuesta.context['eventos']), 2)
        self.assertEqual(len(respuesta.context['secciones']), 2)

    def test_la_semana_5_de_febrero_sin_dias_no_muestra_eventos_de_marzo(self):
        self._crear_evento(
            EventoAuditoria.Acciones.LOGIN,
            cuando=self._momento(date(2026, 3, 1)),
        )

        respuesta = self.client.get(self.url, {'anio': 2026, 'mes': 2, 'semana': 5})

        self.assertEqual(respuesta.context['semana_seleccionada'], 5)
        self.assertEqual(len(respuesta.context['eventos']), 0)
        self.assertEqual(respuesta.context['total_eventos'], 0)

    def test_la_paginacion_es_de_50_y_el_todo_imprime_completo(self):
        for _ in range(51):
            self._crear_evento(EventoAuditoria.Acciones.LOGIN)

        primera = self.client.get(self.url)
        self.assertEqual(len(primera.context['eventos']), 50)
        self.assertTrue(primera.context['page_obj'].has_next())
        self.assertContains(primera, 'Página 1 de 2')

        segunda = self.client.get(self.url, {'page': 2})
        self.assertEqual(len(segunda.context['eventos']), 1)

        completa = self.client.get(self.url, {'todo': '1'})
        self.assertEqual(len(completa.context['eventos']), 51)
        self.assertIsNone(completa.context['page_obj'])
        self.assertContains(completa, 'Imprimir este rango')
        self.assertIn('todo=1', completa.context['print_url'])

    def test_acciones_y_detalles_largos_son_amigables_y_expandibles(self):
        detalle = 'Rechazo por autorización vencida. ' * 12
        self._crear_evento(
            EventoAuditoria.Acciones.QR_RECHAZADO,
            detalle=detalle,
        )

        respuesta = self.client.get(self.url)
        fila = respuesta.context['eventos'][0]

        self.assertEqual(fila['accion_etiqueta'], 'QR rechazado')
        self.assertEqual(fila['color'], 'danger')
        self.assertTrue(fila['expandible'])
        self.assertContains(respuesta, 'Ver más')
        self.assertContains(respuesta, 'audit-detalle-completo')


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class VerificacionDeCuentaTest(TestCase):
    """Confirmación semestral por correo, con 2FA sólo si ya está activo."""

    def setUp(self):
        cache.clear()
        self.admin = Usuario.objects.create_user(
            username='admin-confirmacion',
            rut='91000001-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.usuario = Usuario.objects.create_user(
            username='91000002-2',
            rut='91000002-2',
            rol=Usuario.Roles.APODERADO,
            email='confirmacion@ejemplo.cl',
            password='ClaveSegura123!',
        )
        self.usuario.ultima_confirmacion = timezone.now() - timedelta(days=31)
        self.usuario.save(update_fields=['ultima_confirmacion'])
        self.docente = Usuario.objects.create_user(
            username='docente-confirmacion',
            rut='91000003-3',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )

    def _login(self):
        return self.client.post(
            reverse('administrador:login'),
            {'username': self.usuario.rut, 'password': 'ClaveSegura123!'},
        )

    def _enlace_de_confirmacion(self):
        cuerpo = mail.outbox[0].body
        coincidencia = re.search(r'/cuenta/confirmar/([^/\s]+)/([^/\s]+)', cuerpo)
        self.assertIsNotNone(coincidencia)
        return coincidencia.group(1), coincidencia.group(2)

    def test_vencido_envia_correo_y_no_autentica_hasta_confirmar(self):
        respuesta = self._login()

        self.assertEqual(respuesta.url, reverse('administrador:confirmar_cuenta'))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertIn('confirmacion_cuenta_pendiente', self.client.session)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Confirma tu cuenta', mail.outbox[0].subject)

    def test_enlace_valido_confirma_ingresa_y_no_activa_2fa(self):
        self._login()
        uid, token = self._enlace_de_confirmacion()

        respuesta = self.client.get(
            reverse('administrador:confirmar_cuenta_token', args=[uid, token])
        )

        self.assertEqual(respuesta.url, reverse('apoderado:dashboard'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.usuario.pk)
        self.assertFalse(TOTPDevice.objects.filter(user=self.usuario).exists())
        self.usuario.refresh_from_db()
        self.assertGreater(
            self.usuario.ultima_confirmacion,
            timezone.now() - timedelta(minutes=5),
        )
        self.assertTrue(
            EventoAuditoria.objects.filter(
                usuario=self.usuario,
                accion=EventoAuditoria.Acciones.CUENTA_CONFIRMADA,
                detalle__contains='correo',
            ).exists()
        )

    @override_settings(HABILITAR_2FA=True)
    def test_segundo_factor_y_confirmacion_se_encadenan(self):
        dispositivo = TOTPDevice.objects.create(
            user=self.usuario, name='GESPARVU', confirmed=True
        )
        self.assertEqual(
            self._login().url, reverse('administrador:verificar_2fa')
        )
        codigo = f'{totp(dispositivo.bin_key, step=dispositivo.step, t0=dispositivo.t0, digits=dispositivo.digits):06d}'
        respuesta = self.client.post(
            reverse('administrador:verificar_2fa'), {'codigo': codigo}
        )

        self.assertEqual(respuesta.url, reverse('administrador:confirmar_cuenta'))
        self.assertNotIn('_auth_user_id', self.client.session)
        uid, token = self._enlace_de_confirmacion()
        self.client.get(
            reverse('administrador:confirmar_cuenta_token', args=[uid, token])
        )
        self.assertEqual(int(self.client.session['_auth_user_id']), self.usuario.pk)

    def test_sin_correo_lo_confirma_un_administrador_y_queda_auditoria(self):
        self.usuario.email = ''
        self.usuario.save(update_fields=['email'])
        self.client.force_login(self.admin)

        url = reverse('administrador:usuario_confirmar', args=[self.usuario.pk])
        respuesta = self.client.post(url)
        self.assertEqual(respuesta.status_code, 302)
        self.usuario.refresh_from_db()
        self.assertGreater(
            self.usuario.ultima_confirmacion,
            timezone.now() - timedelta(minutes=5),
        )
        self.assertTrue(
            EventoAuditoria.objects.filter(
                usuario=self.admin,
                accion=EventoAuditoria.Acciones.CUENTA_CONFIRMADA,
                detalle__contains='sin correo',
            ).exists()
        )

        self.client.force_login(self.docente)
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_la_confirmacion_manual_en_el_challenge_exige_administrador(self):
        sesion = self.client.session
        sesion[administrador_views.SESION_CONFIRMACION_KEY] = {
            'user_id': self.usuario.pk,
            'backend': 'django.contrib.auth.backends.ModelBackend',
            'remember_me': False,
        }
        sesion.save()

        respuesta = self.client.post(
            reverse('administrador:confirmar_cuenta'),
            {'accion': 'confirmar_manual'},
        )

        self.assertEqual(respuesta.status_code, 403)
        self.usuario.refresh_from_db()
        self.assertFalse(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.CUENTA_CONFIRMADA
            ).exists()
        )

    def test_los_cortes_son_31_de_julio_y_31_de_diciembre(self):
        self.assertEqual(
            administrador_views._siguiente_corte(date(2026, 1, 1)),
            date(2026, 7, 31),
        )
        self.assertEqual(
            administrador_views._siguiente_corte(date(2026, 8, 1)),
            date(2026, 12, 31),
        )
        self.assertEqual(
            administrador_views._siguiente_corte(date(2026, 11, 27)),
            date(2026, 12, 31),
        )

    def test_confirmar_cerca_del_corte_salta_al_siguiente_semestre(self):
        hoy = date(2026, 12, 28)
        ancla = administrador_views._ancla_confirmacion(self.usuario, hoy)

        self.assertEqual(
            administrador_views._fecha_de_referencia(ancla), date(2026, 12, 31)
        )
        self.usuario.ultima_confirmacion = ancla
        self.usuario.save(update_fields=['ultima_confirmacion'])
        self.assertEqual(
            administrador_views._fecha_limite_confirmacion(self.usuario, hoy),
            date(2027, 7, 31),
        )


def _rut_prueba(cuerpo):
    """Construye un RUN válido para las pruebas de importación."""
    return f'{cuerpo}-{calcular_dv(cuerpo)}'


class ImportacionUsuariosTest(TestCase):
    """La carga Excel se revisa, se aplica toda junta y entrega contraseñas."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-importa',
            rut=_rut_prueba('97000001'),
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)
        self.ruts = {
            'admin': _rut_prueba('97000010'),
            'recepcion': _rut_prueba('97000011'),
            'docente': _rut_prueba('97000012'),
            'titular': _rut_prueba('97000013'),
            'autorizado': _rut_prueba('97000014'),
            'parvulo': _rut_prueba('97000015'),
            'parvulo2': _rut_prueba('97000016'),
        }

    def _excel(self, *, usuarios=None, parvulos=None, autorizados=None, formulas=False,
               legacy_titular=False, estados=False):
        libro = Workbook()
        libro.remove(libro.active)
        hoja_usuarios = libro.create_sheet('Usuarios')
        extras = []
        if legacy_titular:
            extras.append('Es titular')
        if estados:
            extras.extend(('Estado', 'Motivo de baja'))
        encabezados = USUARIOS_HEADERS + tuple(extras)
        hoja_usuarios.append(encabezados)
        if usuarios is None:
            usuarios = [
                [self.ruts['admin'], 'Nueva', 'Admin', '', '', 'ADMIN', '', ''],
                [self.ruts['recepcion'], 'Nueva', 'Recepción', '', '', 'RECEPCION', '', ''],
                [self.ruts['docente'], 'Nueva', 'Docente', '', '', 'DOCENTE', '', '3'],
                [self.ruts['titular'], 'Ana', 'Titular', '', '+56911111111', 'APODERADO', '', ''],
                [self.ruts['autorizado'], 'Luis', 'Autorizado', '', '+56922222222', 'APODERADO', '', ''],
            ]
        for fila in usuarios:
            hoja_usuarios.append(fila)
        if formulas:
            hoja_usuarios['A2'] = '=1+1'

        hoja_parvulos = libro.create_sheet('Párvulos')
        hoja_parvulos.append(PARVULOS_HEADERS)
        if parvulos is None:
            parvulos = [[
                self.ruts['parvulo'], 'Marta', 'Titular', '2020-05-01',
                'NIVEL_MEDIO', '3', self.ruts['titular'], '', '', '', '',
            ]]
        for fila in parvulos:
            hoja_parvulos.append(fila)

        hoja_autorizados = libro.create_sheet('Autorizados')
        hoja_autorizados.append(AUTORIZADOS_HEADERS)
        if autorizados is None:
            autorizados = [[
                self.ruts['parvulo'], self.ruts['autorizado'],
                (timezone.localdate() + timedelta(days=90)).isoformat(),
            ]]
        for fila in autorizados:
            hoja_autorizados.append(fila)

        buffer = BytesIO()
        libro.save(buffer)
        return SimpleUploadedFile(
            'carga.xlsx', buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    def _preparar(self, archivo=None):
        respuesta = self.client.post(
            reverse('administrador:importar_usuarios'),
            {'archivo': archivo or self._excel()},
        )
        self.assertEqual(respuesta.status_code, 200)
        return respuesta

    def test_la_plantilla_se_descarga_con_las_tres_hojas(self):
        respuesta = self.client.get(reverse('administrador:plantilla_usuarios'))

        self.assertEqual(respuesta.status_code, 200)
        libro = load_workbook(BytesIO(respuesta.content))
        self.assertEqual(
            ['Instrucciones', 'Usuarios', 'Párvulos', 'Autorizados'],
            libro.sheetnames,
        )
        self.assertNotIn(
            'contraseña',
            [str(celda.value).lower() for celda in libro['Usuarios'][1]],
        )

    def test_solo_administracion_puede_importar(self):
        rutas = [
            reverse('administrador:plantilla_usuarios'),
            reverse('administrador:importar_usuarios'),
        ]
        for indice, rol in enumerate((
            Usuario.Roles.DOCENTE,
            Usuario.Roles.RECEPCION,
            Usuario.Roles.APODERADO,
        ), start=1):
            usuario = Usuario.objects.create_user(
                username=f'no-admin-{rol}',
                rut=_rut_prueba(f'98{indice:06d}'),
                rol=rol,
                password='ClaveSegura123!',
            )
            with self.subTest(rol=rol):
                self.client.force_login(usuario)
                for url in rutas:
                    self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(
                    self.client.post(
                        reverse('administrador:importar_usuarios'),
                        {'archivo': self._excel()},
                    ).status_code,
                    403,
                )
        self.client.force_login(self.admin)

    def test_preview_no_aplica_y_confirmo_crea_todos_los_registros(self):
        respuesta = self._preparar()
        self.assertContains(respuesta, 'Confirmar y aplicar carga')
        importacion = ImportacionUsuarios.objects.get()
        self.assertEqual(importacion.estado, ImportacionUsuarios.Estados.PENDIENTE)
        self.assertNotIn('password', str(importacion.payload).lower())
        self.assertFalse(Usuario.objects.exclude(pk=self.admin.pk).exists())

        respuesta = self.client.post(
            reverse('administrador:importar_usuarios_confirmar', args=[importacion.token])
        )
        self.assertEqual(respuesta.status_code, 302)
        importacion.refresh_from_db()
        self.assertEqual(importacion.estado, ImportacionUsuarios.Estados.APLICADO)
        self.assertEqual(len(importacion.resultado['creados']), 7)

        administrado = Usuario.objects.get(username=self.ruts['admin'])
        self.assertFalse(administrado.is_superuser)
        self.assertFalse(administrado.is_staff)
        self.assertEqual(administrado.rol, Usuario.Roles.ADMINISTRADOR)
        self.assertTrue(administrado.password_temporal)
        self.assertFalse(administrado.activacion_solicitada)
        docente = Usuario.objects.get(username=self.ruts['docente'])
        self.assertEqual(docente.sala_id, '3')
        self.assertEqual(docente.sala_nivel, 'NIVEL_MEDIO')

        titular = Apoderado.objects.get(rut=self.ruts['titular'])
        self.assertFalse(titular.foto)
        self.assertTrue(titular.foto_pendiente)
        self.assertTrue(titular.es_titular)
        self.assertTrue(titular.notificaciones.filter(
            tipo='CUENTA_CREADA'
        ).exists())
        self.assertTrue(titular.notificaciones.filter(
            tipo='FOTO_PENDIENTE'
        ).exists())

        parvulo = Parvulo.objects.get(rut=self.ruts['parvulo'])
        self.assertEqual(parvulo.apoderado_titular, titular)
        autorizado = Apoderado.objects.get(rut=self.ruts['autorizado'])
        self.assertFalse(autorizado.es_titular)
        self.assertEqual(
            autorizado.notificaciones.filter(tipo='CUENTA_CREADA').count(), 1
        )

    def test_el_excel_de_resultado_entrega_contraseñas_funcionales(self):
        self._preparar()
        importacion = ImportacionUsuarios.objects.get()
        self.client.post(
            reverse('administrador:importar_usuarios_confirmar', args=[importacion.token])
        )
        importacion.refresh_from_db()
        creados = {
            fila['run']: fila['contraseña']
            for fila in importacion.resultado['creados']
        }

        from django.contrib.auth import authenticate
        self.assertIsNotNone(
            authenticate(
                username=self.ruts['titular'],
                password=creados[self.ruts['titular']],
            )
        )

        respuesta = self.client.get(
            reverse('administrador:importar_descargar', args=[importacion.token])
        )
        self.assertEqual(respuesta.status_code, 200)
        libro = load_workbook(BytesIO(respuesta.content))
        filas = list(libro['Creados'].values)
        self.assertEqual(filas[0][:5], ('Tipo', 'RUN', 'Nombre', 'Contraseña temporal', 'Detalle'))
        self.assertEqual(len(filas) - 1, 7)
        self.assertTrue(all(fila[3] for fila in filas[1:] if fila[0] == 'Usuario'))

    def test_un_error_no_crea_staging_ni_registros(self):
        usuarios = [[
            '11111111-0', 'Mal', 'RUN', '', '', 'DOCENTE', '', '3'
        ]]
        respuesta = self._preparar(self._excel(usuarios=usuarios))
        self.assertContains(respuesta, 'no es válido')
        self.assertFalse(ImportacionUsuarios.objects.exists())
        self.assertFalse(Usuario.objects.exclude(pk=self.admin.pk).exists())

    def test_se_rechazan_formulas_extension_y_archivo_grande(self):
        respuesta = self._preparar(self._excel(formulas=True))
        self.assertContains(respuesta, 'no se permiten fórmulas')
        self.assertFalse(ImportacionUsuarios.objects.exists())

        texto = SimpleUploadedFile('carga.txt', b'no excel', content_type='text/plain')
        respuesta = self.client.post(
            reverse('administrador:importar_usuarios'), {'archivo': texto}
        )
        self.assertContains(respuesta, 'extensión .xlsx')

        grande = SimpleUploadedFile(
            'carga.xlsx', b'0' * (2 * 1024 * 1024 + 1),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        respuesta = self.client.post(
            reverse('administrador:importar_usuarios'), {'archivo': grande}
        )
        self.assertContains(respuesta, 'no puede superar los 2 MB')

    def test_otro_administrador_puede_ver_resultado_pero_no_confirmar(self):
        self._preparar()
        importacion = ImportacionUsuarios.objects.get()
        otro = Usuario.objects.create_user(
            username='otro-admin-importa',
            rut=_rut_prueba('97000020'),
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(otro)

        # Confirmar sigue siendo solo para quien prepar? la carga.
        self.assertEqual(
            self.client.post(
                reverse('administrador:importar_usuarios_confirmar', args=[importacion.token])
            ).status_code,
            404,
        )
        importacion.refresh_from_db()
        self.assertEqual(importacion.estado, ImportacionUsuarios.Estados.PENDIENTE)

        # Resultado/descarga de una carga pendiente no se exponen a otro admin.
        for nombre in ('importar_resultado', 'importar_descargar'):
            self.assertEqual(
                self.client.get(
                    reverse(f'administrador:{nombre}', args=[importacion.token])
                ).status_code,
                403,
            )

        # Una vez aplicada, cualquier admin puede consultar resultado y descargar.
        self.client.force_login(self.admin)
        self.client.post(
            reverse('administrador:importar_usuarios_confirmar', args=[importacion.token])
        )
        self.client.force_login(otro)
        for nombre in ('importar_resultado', 'importar_descargar'):
            self.assertEqual(
                self.client.get(
                    reverse(f'administrador:{nombre}', args=[importacion.token])
                ).status_code,
                200,
            )

    def test_repetir_la_carga_no_resetea_contraseñas_ni_duplica(self):
        self._preparar()
        importacion = ImportacionUsuarios.objects.get()
        self.client.post(
            reverse('administrador:importar_usuarios_confirmar', args=[importacion.token])
        )
        usuarios = Usuario.objects.exclude(pk=self.admin.pk).count()

        respuesta = self._preparar()
        self.assertContains(respuesta, 'ya existe una cuenta')
        self.assertEqual(ImportacionUsuarios.objects.count(), 1)
        self.assertEqual(Usuario.objects.exclude(pk=self.admin.pk).count(), usuarios)

        self.client.post(
            reverse('administrador:importar_usuarios_confirmar', args=[importacion.token])
        )
        importacion.refresh_from_db()
        self.assertEqual(importacion.estado, ImportacionUsuarios.Estados.APLICADO)
        self.assertEqual(len(importacion.resultado['creados']), 7)


    def test_fecha_vigencia_pasada_se_rechaza(self):
        respuesta = self._preparar(self._excel(
            autorizados=[[self.ruts['parvulo'], self.ruts['autorizado'], '2020-01-01']],
        ))
        self.assertContains(respuesta, 'no puede ser una fecha pasada')
        self.assertFalse(ImportacionUsuarios.objects.exists())

    def test_fecha_vigencia_mas_de_un_anio_se_rechaza(self):
        fecha = (timezone.localdate() + timedelta(days=400)).isoformat()
        respuesta = self._preparar(self._excel(
            autorizados=[[self.ruts['parvulo'], self.ruts['autorizado'], fecha]],
        ))
        self.assertContains(respuesta, 'no puede superar 1 año')
        self.assertFalse(ImportacionUsuarios.objects.exists())

    def test_fecha_vigencia_vacia_se_permite(self):
        respuesta = self._preparar(self._excel(
            autorizados=[[self.ruts['parvulo'], self.ruts['autorizado'], '']],
        ))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(ImportacionUsuarios.objects.exists())

    def test_columna_es_titular_legacy_se_acepta_y_se_ignora(self):
        respuesta = self._preparar(self._excel(legacy_titular=True))
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(ImportacionUsuarios.objects.exists())

    def test_run_cruzado_entre_usuario_y_parvulo_se_rechaza(self):
        parvulos = [[
            self.ruts['titular'], 'Marta', 'Titular', '2020-05-01',
            'NIVEL_MEDIO', '3', self.ruts['titular'], '', '', '', '',
        ]]
        respuesta = self._preparar(self._excel(parvulos=parvulos))
        self.assertContains(respuesta, 'aparece como usuario y como párvulo')
        self.assertFalse(ImportacionUsuarios.objects.exists())

    def test_limite_de_filas_es_por_hoja_y_no_por_total(self):
        usuarios = [
            [self.ruts['titular'], 'Ana', 'Titular', '', '+56911111111', 'APODERADO', '', ''],
            [self.ruts['autorizado'], 'Luis', 'Autorizado', '', '+56922222222', 'APODERADO', '', ''],
        ]
        parvulos = [
            [
                self.ruts['parvulo'], 'Marta', 'Titular', '2020-05-01',
                'NIVEL_MEDIO', '3', self.ruts['titular'], '', '', '', '',
            ],
            [
                self.ruts['parvulo2'], 'Pedro', 'Titular', '2021-05-01',
                'NIVEL_MEDIO', '3', self.ruts['titular'], '', '', '', '',
            ],
        ]
        with patch('administrador.services.importacion_usuarios.MAX_FILAS', 2):
            respuesta = self._preparar(self._excel(
                usuarios=usuarios, parvulos=parvulos, autorizados=[],
            ))
        self.assertNotContains(respuesta, 'máximo total')
        self.assertTrue(ImportacionUsuarios.objects.exists())

    def test_reimportacion_actualiza_vigencia_existente(self):
        from types import SimpleNamespace

        from apoderado.models import AutorizacionRetiro

        from .services.importacion_usuarios import aplicar_importacion

        titular = Apoderado.objects.create(
            rut=self.ruts['titular'], nombres='Ana', apellidos='Titular',
            telefono_contacto='+56911111111',
        )
        tercero = Apoderado.objects.create(
            rut=self.ruts['autorizado'], nombres='Luis', apellidos='Autorizado',
            telefono_contacto='+56922222222',
        )
        parvulo = Parvulo.objects.create(
            rut=self.ruts['parvulo'], nombre='Marta', apellido='Titular',
            fecha_nacimiento=date(2020, 5, 1), sala_nivel='NIVEL_MEDIO',
            apoderado_titular=titular,
        )
        autorizacion = AutorizacionRetiro.objects.create(
            parvulo=parvulo, apoderado=tercero,
            fecha_vigencia=date(2026, 1, 1), creada_por=self.admin,
        )
        registro = SimpleNamespace(payload={
            'usuarios': [],
            'parvulos': [],
            'autorizados': [{
                'parvulo_run': parvulo.rut,
                'autorizado_run': tercero.rut,
                'vigente_hasta': '2026-12-31',
            }],
        })

        aplicar_importacion(registro, self.admin)

        autorizacion.refresh_from_db()
        self.assertEqual(autorizacion.fecha_vigencia, date(2026, 12, 31))

    def test_la_plantilla_incluye_estado_y_motivo_opcionales(self):
        respuesta = self.client.get(reverse('administrador:plantilla_usuarios'))

        libro = load_workbook(BytesIO(respuesta.content))
        encabezados = [celda.value for celda in libro['Usuarios'][1]]
        self.assertEqual(
            encabezados,
            list(USUARIOS_HEADERS) + ['Estado', 'Motivo de baja', 'Clave temporal'],
        )
        instrucciones = ' '.join(
            str(celda.value) for celda in libro['Instrucciones']['B']
        )
        self.assertIn('SUSPENDIDA', instrucciones)
        self.assertIn('no puede importarse suspendido', instrucciones)

    def test_estados_opcionales_crean_cuentas_con_o_sin_acceso(self):
        usuarios = [
            [
                self.ruts['recepcion'], 'Nueva', 'Recepción', '', '',
                'RECEPCION', '', '', 'ACTIVA', '',
            ],
            [
                self.ruts['docente'], 'Nueva', 'Docente', '', '',
                'DOCENTE', 'NIVEL_MEDIO', '3', 'SUSPENDIDA',
                'Licencia médica',
            ],
            [
                self.ruts['titular'], 'Ana', 'Titular', '', '',
                'APODERADO', '', '', 'DESACTIVADA', 'Retiro voluntario',
            ],
        ]
        respuesta = self._preparar(self._excel(
            usuarios=usuarios, parvulos=[], autorizados=[], estados=True,
        ))
        self.assertContains(respuesta, 'Suspendida')
        self.assertContains(respuesta, 'Desactivada')

        importacion = ImportacionUsuarios.objects.get()
        self.assertEqual(len(importacion.payload['usuarios']), 3)
        self.client.post(
            reverse(
                'administrador:importar_usuarios_confirmar',
                args=[importacion.token],
            )
        )

        activa = Usuario.objects.get(username=self.ruts['recepcion'])
        suspendida = Usuario.objects.get(username=self.ruts['docente'])
        desactivada = Usuario.objects.get(username=self.ruts['titular'])

        self.assertTrue(activa.is_active)
        self.assertEqual(activa.tipo_baja, '')
        self.assertFalse(suspendida.is_active)
        self.assertEqual(suspendida.tipo_baja, Usuario.TiposBaja.SUSPENSION)
        self.assertEqual(suspendida.motivo_baja, 'Licencia médica')
        self.assertIsNotNone(suspendida.baja_en)
        self.assertEqual(suspendida.baja_por, self.admin)
        self.assertFalse(desactivada.is_active)
        self.assertEqual(desactivada.tipo_baja, Usuario.TiposBaja.DESACTIVACION)
        self.assertEqual(desactivada.motivo_baja, 'Retiro voluntario')

        perfil = Apoderado.objects.get(rut=self.ruts['titular'])
        self.assertEqual(perfil.usuario, desactivada)
        self.assertFalse(perfil.notificaciones.exists())

        importacion.refresh_from_db()
        self.assertEqual(importacion.resultado['resumen']['reutilizados'], 0)
        self.assertEqual(importacion.resultado['resumen']['omitidos'], 0)

    def test_un_admin_no_puede_importarse_suspendido(self):
        usuarios = [[
            self.ruts['admin'], 'Nuevo', 'Admin', '', '', 'ADMIN', '', '',
            'SUSPENDIDA', '',
        ]]
        respuesta = self._preparar(self._excel(
            usuarios=usuarios, parvulos=[], autorizados=[], estados=True,
        ))

        self.assertContains(
            respuesta, 'un administrador no puede importarse suspendido'
        )
        self.assertFalse(ImportacionUsuarios.objects.exists())

    def test_estado_invalido_y_motivo_en_activa_se_rechazan(self):
        usuarios = [
            [
                self.ruts['recepcion'], 'Nueva', 'Recepción', '', '',
                'RECEPCION', '', '', 'VACACIONES', '',
            ],
            [
                self.ruts['docente'], 'Nueva', 'Docente', '', '',
                'DOCENTE', 'NIVEL_MEDIO', '3', 'ACTIVA', 'No corresponde',
            ],
        ]
        respuesta = self._preparar(self._excel(
            usuarios=usuarios, parvulos=[], autorizados=[], estados=True,
        ))

        self.assertContains(respuesta, 'VACACIONES')
        self.assertContains(respuesta, 'no válido')
        self.assertContains(
            respuesta,
            'solo aplica a cuentas suspendidas o desactivadas',
        )
        self.assertFalse(ImportacionUsuarios.objects.exists())

    def _crear_cuenta_dada_de_baja(self, rol=Usuario.Roles.APODERADO):
        usuario = Usuario.objects.create_user(
            username=self.ruts['titular'],
            rut=self.ruts['titular'],
            email='antiguo@ejemplo.cl',
            first_name='Antigua',
            last_name='Persona',
            telefono='+56900000000',
            rol=rol,
            password='ClaveOriginal123!',
            is_active=False,
            tipo_baja=Usuario.TiposBaja.SUSPENSION,
            motivo_baja='Motivo original',
        )
        if rol == Usuario.Roles.APODERADO:
            Apoderado.objects.create(
                usuario=usuario,
                rut=usuario.rut,
                nombres='Antigua',
                apellidos='Persona',
                telefono_contacto='+56900000000',
            )
        return usuario

    def _excel_conflicto(self):
        return self._excel(
            usuarios=[[
                self.ruts['titular'], 'Ana', 'Actualizada', 'nueva@ejemplo.cl',
                '+56999999999', 'APODERADO', '', '', 'ACTIVA', '',
            ]],
            parvulos=[], autorizados=[], estados=True,
        )

    def test_run_suspendido_se_reutiliza_sin_cambiar_rol_ni_clave(self):
        usuario = self._crear_cuenta_dada_de_baja()
        clave_anterior = usuario.password

        respuesta = self._preparar(self._excel_conflicto())
        self.assertContains(respuesta, 'Reutilizar y reactivar')
        self.assertContains(respuesta, 'Suspensión temporal')
        importacion = ImportacionUsuarios.objects.get()
        self.assertEqual(
            importacion.payload['usuarios'][0]['conflicto']['usuario_id'],
            usuario.pk,
        )

        respuesta = self.client.post(
            reverse(
                'administrador:importar_usuarios_confirmar',
                args=[importacion.token],
            ),
            {'reutilizar': ['2']},
        )
        self.assertEqual(respuesta.status_code, 302)

        usuario.refresh_from_db()
        self.assertTrue(usuario.is_active)
        self.assertEqual(usuario.tipo_baja, '')
        self.assertEqual(usuario.rol, Usuario.Roles.APODERADO)
        self.assertEqual(usuario.password, clave_anterior)
        self.assertTrue(usuario.check_password('ClaveOriginal123!'))
        self.assertEqual(usuario.first_name, 'Ana')
        self.assertEqual(usuario.last_name, 'Actualizada')
        self.assertEqual(usuario.email, 'nueva@ejemplo.cl')
        self.assertEqual(usuario.telefono, '+56999999999')

        perfil = Apoderado.objects.get(rut=self.ruts['titular'])
        self.assertEqual(perfil.usuario, usuario)
        self.assertEqual(perfil.nombres, 'Ana')
        self.assertEqual(perfil.telefono_contacto, '+56999999999')

        importacion.refresh_from_db()
        self.assertEqual(len(importacion.resultado['reutilizados']), 1)
        self.assertEqual(importacion.resultado['omitidos'], [])
        self.assertTrue(EventoAuditoria.objects.filter(
            accion=EventoAuditoria.Acciones.REACTIVACION_CUENTA,
            usuario=self.admin,
        ).exists())

        descarga = self.client.get(
            reverse('administrador:importar_descargar', args=[importacion.token])
        )
        libro = load_workbook(BytesIO(descarga.content))
        self.assertIn('Reutilizados', libro.sheetnames)
        self.assertEqual(libro['Reutilizados']['B2'].value, self.ruts['titular'])
        self.assertIn('contraseña actual', libro['Reutilizados']['D2'].value)

    def test_conflicto_omitido_conserva_la_cuenta_suspendida(self):
        usuario = self._crear_cuenta_dada_de_baja()

        self._preparar(self._excel_conflicto())
        importacion = ImportacionUsuarios.objects.get()
        self.client.post(
            reverse(
                'administrador:importar_usuarios_confirmar',
                args=[importacion.token],
            )
        )

        usuario.refresh_from_db()
        self.assertFalse(usuario.is_active)
        self.assertEqual(usuario.tipo_baja, Usuario.TiposBaja.SUSPENSION)
        self.assertEqual(usuario.motivo_baja, 'Motivo original')
        self.assertEqual(usuario.email, 'antiguo@ejemplo.cl')
        self.assertEqual(usuario.first_name, 'Antigua')
        self.assertFalse(EventoAuditoria.objects.filter(
            accion=EventoAuditoria.Acciones.REACTIVACION_CUENTA,
        ).exists())

        importacion.refresh_from_db()
        self.assertEqual(importacion.resultado['creados'], [])
        self.assertEqual(importacion.resultado['reutilizados'], [])
        self.assertEqual(len(importacion.resultado['omitidos']), 1)
        self.assertIn(
            'omitida por decisión de administración',
            importacion.resultado['omitidos'][0]['motivo'],
        )

    def test_run_con_rol_distinto_es_error_duro(self):
        self._crear_cuenta_dada_de_baja(rol=Usuario.Roles.DOCENTE)

        respuesta = self._preparar(self._excel_conflicto())

        self.assertContains(respuesta, 'el rol del archivo')
        self.assertContains(respuesta, 'no coincide')
        self.assertFalse(ImportacionUsuarios.objects.exists())


class ClaveTemporalPrimerIngresoTest(TestCase):
    """Las cuentas importadas usan una clave temporal que debe cambiarse."""

    run_prueba = '12345678-5'
    clave = 'ClaveTemporal123!'

    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            username=self.run_prueba,
            rut=self.run_prueba,
            rol=Usuario.Roles.APODERADO,
            password=self.clave,
            password_temporal=True,
        )
        self.login_url = reverse('administrador:login')
        self.activar_url = reverse('administrador:activar_cuenta')

    def test_la_clave_temporal_es_estable_por_run_y_cumple_la_politica(self):
        from .forms import validar_password_estricta

        primera = password_temporal_para_run(self.run_prueba)
        segunda = password_temporal_para_run(self.run_prueba)

        self.assertEqual(primera, segunda)
        self.assertNotEqual(primera, password_temporal_para_run('87654321-K'))
        validar_password_estricta(primera)

    def test_el_login_con_clave_temporal_pide_cambiarla_antes_de_entrar(self):
        respuesta = self.client.post(self.login_url, {
            'username': self.run_prueba, 'password': self.clave,
        })

        self.assertRedirects(respuesta, self.activar_url, fetch_redirect_response=False)
        self.assertFalse(self.client.session.get('_auth_user_id'))

        respuesta = self.client.post(self.activar_url, {
            'accion': 'cambiar',
            'password_actual': self.clave,
            'password1': 'NuevaClave123!',
            'password2': 'NuevaClave123!',
        })

        self.assertRedirects(
            respuesta, reverse('apoderado:dashboard'), fetch_redirect_response=False
        )
        self.usuario.refresh_from_db()
        self.assertFalse(self.usuario.password_temporal)
        self.assertTrue(self.usuario.check_password('NuevaClave123!'))
        self.assertTrue(self.client.session.get('_auth_user_id'))

    def test_el_usuario_puede_solicitar_activacion_a_administracion(self):
        self.client.post(self.login_url, {
            'username': self.run_prueba, 'password': self.clave,
        })

        respuesta = self.client.post(self.activar_url, {'accion': 'solicitar'})

        self.assertRedirects(respuesta, self.activar_url, fetch_redirect_response=False)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.activacion_solicitada)
        self.assertTrue(self.usuario.password_temporal)


class EdicionDeUsuarioYReemplazoDeTitularTest(TestCase):
    """Administración puede activar cuentas y reasignar el titular de un párvulo."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-editor',
            rut='98000001-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)

        anterior_usuario = Usuario.objects.create_user(
            username='titular-anterior',
            rut='98000002-2',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.anterior = Apoderado.objects.create(
            usuario=anterior_usuario,
            rut='98000002-2',
            nombres='Ana',
            apellidos='Anterior',
            telefono_contacto='+56911111111',
        )
        self.parvulo = Parvulo.objects.create(
            rut='98000003-3',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            apoderado_titular=self.anterior,
        )
        self.anterior.refresh_from_db()
        self.assertTrue(self.anterior.es_titular)

        self.nuevo_usuario = Usuario.objects.create_user(
            username='titular-nuevo',
            rut='98000004-4',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
            is_active=False,
        )
        self.nuevo = Apoderado.objects.create(
            usuario=self.nuevo_usuario,
            rut='98000004-4',
            nombres='Beto',
            apellidos='Nuevo',
            telefono_contacto='+56922222222',
            foto_pendiente=True,
        )
        self.url = reverse(
            'administrador:usuario_editar', args=[self.nuevo_usuario.pk]
        )
        self.datos = {
            'rut': self.nuevo.rut,
            'first_name': self.nuevo.nombres,
            'last_name': self.nuevo.apellidos,
            'email': '',
            'telefono': self.nuevo.telefono_contacto,
            'rol': Usuario.Roles.APODERADO,
            'sala_nivel': '',
            'sala': '',
            'parvulos_a_cargo': [self.parvulo.pk],
            'password1': '',
            'password2': '',
        }

    def test_el_reemplazo_de_titular_exige_confirmacion_y_avisa_a_ambos(self):
        respuesta = self.client.post(self.url, self.datos)

        self.assertEqual(respuesta.status_code, 200)
        self.parvulo.refresh_from_db()
        self.assertEqual(self.parvulo.apoderado_titular, self.anterior)

        self.datos['confirmar_reemplazo_titular'] = 'on'
        respuesta = self.client.post(self.url, self.datos)

        self.assertEqual(respuesta.status_code, 302)
        self.parvulo.refresh_from_db()
        self.nuevo.refresh_from_db()
        self.anterior.refresh_from_db()
        self.nuevo_usuario.refresh_from_db()
        self.assertEqual(self.parvulo.apoderado_titular, self.nuevo)
        self.assertTrue(self.nuevo.es_titular)
        self.assertFalse(self.anterior.es_titular)
        # Editar la ficha ya no cambia el acceso: el estado se gestiona con las
        # acciones de suspensión, desactivación y reactivación.
        self.assertFalse(self.nuevo_usuario.is_active)
        self.assertTrue(
            self.nuevo.notificaciones.filter(tipo='TITULAR_ASIGNADO').exists()
        )
        self.assertTrue(
            self.anterior.notificaciones.filter(tipo='TITULAR_CAMBIADO').exists()
        )


class EstadosDeCuentaTest(TestCase):
    """Suspender, desactivar y reactivar sin borrar cuentas ni historial."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-estados',
            rut='91000000-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.admin)
        self.apoderado = Usuario.objects.create_user(
            username='apoderado-estados',
            rut='91000001-2',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
            email='apoderado@ejemplo.cl',
        )
        self.perfil = Apoderado.objects.create(
            usuario=self.apoderado,
            rut=self.apoderado.rut,
            nombres='Ana',
            apellidos='Estado',
            telefono_contacto='+56911111111',
        )

    def _usuario_dado_de_baja(self, numero, nombre, tipo_baja,
                              rol=Usuario.Roles.DOCENTE):
        return Usuario.objects.create_user(
            username=f'cuenta-{numero}',
            rut=f'91000{numero}-3',
            first_name=nombre,
            last_name='de Prueba',
            rol=rol,
            password='ClaveSegura123!',
            is_active=False,
            tipo_baja=tipo_baja,
            motivo_baja=f'Motivo {nombre}',
        )

    def test_suspender_corta_el_acceso_y_registra_el_motivo(self):
        respuesta = self.client.post(
            reverse('administrador:cuenta_suspender', args=[self.apoderado.pk]),
            {
                'motivo': 'Licencia médica',
                'reactivacion_prevista': '2026-12-31',
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.apoderado.refresh_from_db()
        self.assertFalse(self.apoderado.is_active)
        self.assertEqual(
            self.apoderado.tipo_baja, Usuario.TiposBaja.SUSPENSION
        )
        self.assertEqual(self.apoderado.motivo_baja, 'Licencia médica')
        self.assertEqual(
            self.apoderado.reactivacion_prevista, date(2026, 12, 31)
        )
        self.assertEqual(self.apoderado.baja_por, self.admin)
        self.assertIsNotNone(self.apoderado.baja_en)

        from django.contrib.auth import authenticate
        self.assertIsNone(authenticate(
            username=self.apoderado.username,
            password='ClaveSegura123!',
        ))

        evento = EventoAuditoria.objects.get(
            accion=EventoAuditoria.Acciones.SUSPENSION_CUENTA
        )
        self.assertEqual(evento.usuario, self.admin)
        self.assertIn('Licencia médica', evento.detalle)

        listado = self.client.get(reverse('administrador:cuentas_suspension'))
        self.assertContains(listado, 'apoderado-estados')
        self.assertContains(listado, 'Licencia médica')

    def test_no_se_puede_suspender_a_si_mismo_ni_al_ultimo_admin(self):
        from .services import cuentas

        with self.assertRaisesMessage(
            cuentas.CuentaNoGestionable, 'tu propia cuenta'
        ):
            cuentas.suspender(self.admin, self.admin)

        actor_inactivo = Usuario.objects.create_user(
            username='admin-inactivo-estados',
            rut='91000009-9',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
            is_active=False,
            tipo_baja=Usuario.TiposBaja.DESACTIVACION,
        )
        with self.assertRaisesMessage(
            cuentas.CuentaNoGestionable, 'último administrador activo'
        ):
            cuentas.desactivar(self.admin, actor_inactivo)

        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_desactivar_y_reactivar_cambian_el_estado_y_auditan(self):
        from .services import cuentas

        cuentas.suspender(self.apoderado, self.admin, motivo='Temporal')
        cuentas.desactivar(self.apoderado, self.admin)
        self.apoderado.refresh_from_db()
        self.assertFalse(self.apoderado.is_active)
        self.assertEqual(
            self.apoderado.tipo_baja, Usuario.TiposBaja.DESACTIVACION
        )
        self.assertEqual(self.apoderado.motivo_baja, 'Temporal')

        cuentas.reactivar(self.apoderado, self.admin, 'prueba')
        self.apoderado.refresh_from_db()
        self.assertTrue(self.apoderado.is_active)
        self.assertEqual(self.apoderado.tipo_baja, '')
        self.assertIsNone(self.apoderado.baja_en)
        self.assertIsNone(self.apoderado.baja_por)
        self.assertIsNone(self.apoderado.reactivacion_prevista)

        acciones = list(
            EventoAuditoria.objects.filter(usuario=self.admin)
            .order_by('fecha_hora')
            .values_list('accion', flat=True)
        )
        self.assertEqual(acciones, [
            EventoAuditoria.Acciones.SUSPENSION_CUENTA,
            EventoAuditoria.Acciones.DESACTIVACION_CUENTA,
            EventoAuditoria.Acciones.REACTIVACION_CUENTA,
        ])

    def test_la_pantalla_separa_estados_y_permite_buscar_y_filtrar(self):
        suspendida = self._usuario_dado_de_baja(
            '01', 'Suspendida', Usuario.TiposBaja.SUSPENSION
        )
        desactivada = self._usuario_dado_de_baja(
            '02', 'Desactivada', Usuario.TiposBaja.DESACTIVACION
        )
        self._usuario_dado_de_baja('03', 'Legacy', '')
        url = reverse('administrador:cuentas_suspension')

        suspendidas = self.client.get(url)
        self.assertContains(suspendidas, suspendida.get_full_name())
        self.assertNotContains(suspendidas, desactivada.get_full_name())

        desactivadas = self.client.get(url, {'estado': 'DESACTIVADA'})
        self.assertContains(desactivadas, desactivada.get_full_name())
        self.assertNotContains(desactivadas, suspendida.get_full_name())

        busqueda = self.client.get(url, {'q': 'Suspendida'})
        self.assertContains(busqueda, suspendida.get_full_name())
        self.assertNotContains(busqueda, desactivada.get_full_name())

        por_rol = self.client.get(url, {'rol': Usuario.Roles.DOCENTE})
        self.assertEqual(por_rol.context['page_obj'].paginator.per_page, 50)
        self.assertEqual(por_rol.context['total_cuentas'], 1)
        self.assertContains(por_rol, suspendida.get_full_name())

    def test_acciones_masivas_reactivan_y_desactivan(self):
        from .services import cuentas

        otro = Usuario.objects.create_user(
            username='otro-masivo',
            rut='91000010-4',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
        )
        cuentas.suspender(self.apoderado, self.admin)
        cuentas.suspender(otro, self.admin)
        url = reverse('administrador:cuentas_accion_masiva')

        respuesta = self.client.post(url, {
            'accion': 'desactivar',
            'ids': [self.apoderado.pk, otro.pk],
        })
        self.assertEqual(respuesta.status_code, 302)
        self.apoderado.refresh_from_db()
        otro.refresh_from_db()
        self.assertEqual(
            self.apoderado.tipo_baja, Usuario.TiposBaja.DESACTIVACION
        )
        self.assertEqual(otro.tipo_baja, Usuario.TiposBaja.DESACTIVACION)

        respuesta = self.client.post(url, {
            'accion': 'reactivar',
            'ids': [self.apoderado.pk, otro.pk],
        })
        self.assertEqual(respuesta.status_code, 302)
        self.apoderado.refresh_from_db()
        otro.refresh_from_db()
        self.assertTrue(self.apoderado.is_active)
        self.assertTrue(otro.is_active)

    def test_solo_administracion_gestiona_cuentas(self):
        self.client.force_login(self.apoderado)
        self.assertEqual(
            self.client.get(reverse('administrador:cuentas_suspension')).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse(
                    'administrador:cuenta_suspender',
                    args=[self.apoderado.pk],
                )
            ).status_code,
            403,
        )

    def test_editar_la_ficha_no_expone_ni_cambia_el_acceso(self):
        from .forms import UsuarioAdminUpdateForm

        form = UsuarioAdminUpdateForm(instance=self.apoderado)
        self.assertNotIn('is_active', form.fields)

        self.client.post(
            reverse('administrador:cuenta_suspender', args=[self.apoderado.pk]),
            {'motivo': 'Temporal'},
        )
        self.apoderado.refresh_from_db()
        self.assertFalse(self.apoderado.is_active)

        self.perfil.foto_pendiente = True
        self.perfil.save(update_fields=['foto_pendiente'])

        datos = {
            'rut': self.apoderado.rut,
            'first_name': 'Ana',
            'last_name': 'Estado',
            'email': self.apoderado.email,
            'telefono': '+56911111111',
            'rol': Usuario.Roles.APODERADO,
            'sala_nivel': '',
            'sala': '',
            'parvulos_a_cargo': [],
            'password1': '',
            'password2': '',
        }
        respuesta = self.client.post(
            reverse('administrador:usuario_editar', args=[self.apoderado.pk]),
            datos,
        )
        self.assertEqual(respuesta.status_code, 302)
        self.apoderado.refresh_from_db()
        self.assertFalse(self.apoderado.is_active)
        self.assertEqual(
            self.apoderado.tipo_baja, Usuario.TiposBaja.SUSPENSION
        )

    def test_la_lista_de_usuarios_filtra_por_estado_de_cuenta(self):
        suspendida = self._usuario_dado_de_baja(
            '11', 'Suspendida', Usuario.TiposBaja.SUSPENSION
        )
        desactivada = self._usuario_dado_de_baja(
            '12', 'Desactivada', Usuario.TiposBaja.DESACTIVACION
        )
        pendiente = Usuario.objects.create_user(
            username='pendiente-filtro',
            rut='91000130-5',
            first_name='Pendiente',
            last_name='Filtro',
            rol=Usuario.Roles.RECEPCION,
            password='ClaveSegura123!',
            password_temporal=True,
        )
        solicitud = Usuario.objects.create_user(
            username='solicitud-filtro',
            rut='91000140-2',
            first_name='Solicitud',
            last_name='Filtro',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
            activacion_solicitada=True,
        )
        url = reverse('administrador:usuarios')

        activas = self.client.get(url, {'estado': 'activos'})
        self.assertContains(activas, self.apoderado.username)
        self.assertNotContains(activas, suspendida.get_full_name())
        self.assertNotContains(activas, desactivada.get_full_name())

        suspendidas = self.client.get(url, {'estado': 'suspendidos'})
        self.assertContains(suspendidas, suspendida.get_full_name())
        self.assertNotContains(suspendidas, desactivada.get_full_name())

        desactivadas = self.client.get(url, {'estado': 'desactivados'})
        self.assertContains(desactivadas, desactivada.get_full_name())
        self.assertNotContains(desactivadas, suspendida.get_full_name())

        pendientes = self.client.get(url, {'estado': 'pendientes'})
        self.assertContains(pendientes, pendiente.get_full_name())
        self.assertNotContains(pendientes, solicitud.get_full_name())

        solicitudes = self.client.get(url, {'estado': 'solicitudes'})
        self.assertContains(solicitudes, solicitud.get_full_name())
        self.assertNotContains(solicitudes, pendiente.get_full_name())
