import shutil
import tempfile
from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from PIL import Image
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apoderado.models import Apoderado
from docente.models import Asistencia, Parvulo

from .models import PeriodoEscolar, Usuario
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
            sala=Usuario.Salas.SALA_3,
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
            sala=Usuario.Salas.SALA_3,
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
