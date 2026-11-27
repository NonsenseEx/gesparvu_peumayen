from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from administrador.models import PeriodoEscolar, Usuario, periodo_activo
from apoderado.models import Apoderado

from .forms import ObservacionPersonalForm, PerfilDocenteForm
from .models import (
    Asistencia,
    InformacionImportante,
    Novedad,
    ObservacionPersonal,
    Parvulo,
)


class RegistroDeNovedadesTest(TestCase):
    """El registro de novedades debe persistir y respetar la sala del docente."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente1',
            rut='12345678-9',
            rol=Usuario.Roles.DOCENTE,
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='11222333-4',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56912345678',
        )
        self.parvulo = Parvulo.objects.create(
            rut='22333444-5',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Usuario.Salas.SALA_3,
            apoderado_titular=self.apoderado,
        )
        self.url = reverse('docente:registrar_actividad')
        self.client.force_login(self.docente)

    def test_guarda_la_novedad_con_categoria_otro(self):
        respuesta = self.client.post(self.url, {
            'parvulo': self.parvulo.pk,
            'categoria': 'otro',
            'observaciones': 'Se negó a almorzar.',
        })

        self.assertEqual(respuesta.status_code, 302)
        novedad = Novedad.objects.get()
        self.assertEqual(novedad.parvulo, self.parvulo)
        self.assertEqual(novedad.registrado_por, self.docente)
        self.assertEqual(novedad.categoria, 'otro')
        self.assertEqual(novedad.observaciones, 'Se negó a almorzar.')

    def test_el_docente_puede_registrar_en_cualquiera_de_las_10_salas(self):
        otro = Parvulo.objects.create(
            rut='33444555-6',
            nombre='Sofía',
            apellido='López',
            fecha_nacimiento=date(2020, 1, 1),
            sala_nivel=Parvulo.Niveles.TRANSICION,
            sala=Usuario.Salas.SALA_7,
            apoderado_titular=self.apoderado,
        )

        respuesta = self.client.post(self.url, {
            'parvulo': otro.pk,
            'categoria': 'salud',
            'observaciones': 'Fiebre.',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Novedad.objects.get().parvulo, otro)

    def test_rechaza_una_categoria_inexistente(self):
        respuesta = self.client.post(self.url, {
            'parvulo': self.parvulo.pk,
            'categoria': 'inexistente',
            'observaciones': 'Observación de prueba.',
        })

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Novedad.objects.count(), 0)


class AsistenciaPorSalaTest(TestCase):
    """El docente marca asistencia solo para los párvulos de la sala elegida."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente2',
            rut='44445555-6',
            rol=Usuario.Roles.DOCENTE,
            sala_nivel=Parvulo.Niveles.SALA_CUNA,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='55556666-7',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56912345678',
        )
        self.en_sala_a = Parvulo.objects.create(
            rut='66667777-8',
            nombre='Nina',
            apellido='Ruiz',
            fecha_nacimiento=date(2021, 3, 1),
            sala_nivel=Parvulo.Niveles.SALA_CUNA,
            sala=Usuario.Salas.SALA_1,
            apoderado_titular=self.apoderado,
        )
        self.en_sala_b = Parvulo.objects.create(
            rut='77778888-9',
            nombre='Bruno',
            apellido='Ruiz',
            fecha_nacimiento=date(2021, 4, 1),
            sala_nivel=Parvulo.Niveles.SALA_CUNA,
            sala=Usuario.Salas.SALA_2,
            apoderado_titular=self.apoderado,
        )
        self.url = reverse('docente:asistencia_sala')
        self.client.force_login(self.docente)

    def test_el_docente_puede_elegir_la_sala_y_marcar_asistencia(self):
        respuesta = self.client.post(
            self.url,
            {
                'nivel': Parvulo.Niveles.SALA_CUNA,
                'sala': Usuario.Salas.SALA_1,
                'presentes': [self.en_sala_a.pk, self.en_sala_b.pk],
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        asistencias = Asistencia.objects.filter(fecha=timezone.localdate())
        self.assertEqual(asistencias.count(), 1)
        self.assertEqual(asistencias.get().parvulo, self.en_sala_a)
        self.en_sala_a.refresh_from_db()
        self.assertEqual(self.en_sala_a.estado_actual, Parvulo.Estados.PRESENTE)

    def test_la_sala_no_seleccionada_no_se_ve_afectada(self):
        respuesta = self.client.get(
            self.url,
            {'nivel': Parvulo.Niveles.SALA_CUNA, 'sala': Usuario.Salas.SALA_2},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            [fila['parvulo'] for fila in respuesta.context['filas']],
            [self.en_sala_b],
        )


class EstructuraDelMenuDocenteTest(TestCase):
    """El menú del docente se reduce a chat, mi sala y perfil."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente3',
            rut='88889999-0',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.docente)

    def test_las_10_salas_estan_ordenadas_por_nivel(self):
        respuesta = self.client.get(reverse('docente:mi_sala'))
        self.assertEqual(respuesta.status_code, 200)

        tarjetas = respuesta.context['salas']
        self.assertEqual([s['numero'] for s in tarjetas], [str(n) for n in range(1, 11)])
        self.assertEqual(
            [s['nivel'] for s in tarjetas],
            ['Sala Cuna'] * 2 + ['Nivel Medio'] * 4 + ['Transición'] * 4,
        )

    def test_el_nivel_se_deriva_de_la_sala_elegida(self):
        respuesta = self.client.get(
            reverse('docente:mi_sala'),
            {'sala': Usuario.Salas.SALA_5},
        )
        self.assertEqual(respuesta.context['nivel_seleccionado'], Parvulo.Niveles.NIVEL_MEDIO)
        self.assertEqual(respuesta.context['sala_seleccionada'], Usuario.Salas.SALA_5)

    def test_las_vistas_del_nuevo_menu_responden(self):
        for nombre in ('docente:chat', 'docente:mi_sala', 'docente:perfil'):
            with self.subTest(nombre=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)

    def test_el_dashboard_enlaza_el_chat_privado_y_no_el_canal_compartido(self):
        respuesta = self.client.get(reverse('docente:mi_sala'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, reverse('docente:chat'))
        self.assertNotContains(respuesta, 'id="chat-docente"')


class ObservacionPersonalTest(TestCase):
    """La ficha de observación se guarda en el historial del párvulo."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente4',
            rut='99990000-1',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='10101010-2',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56912345678',
        )
        self.parvulo = Parvulo.objects.create(
            rut='20202020-3',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.TRANSICION,
            sala=Usuario.Salas.SALA_8,
            apoderado_titular=self.apoderado,
        )
        self.client.force_login(self.docente)

    def test_registra_y_muestra_la_observacion_en_la_ficha(self):
        url = reverse('docente:registrar_observacion', args=[self.parvulo.pk])
        respuesta = self.client.post(url, {
            'fecha': '2026-11-25',
            'hora': '10:30',
            'gravedad': 'MEDIA',
            'descripcion': 'Se aisló durante el juego.',
            'sugerencia': 'Acompañarlo en grupos pequeños.',
        })
        self.assertEqual(respuesta.status_code, 302)

        observacion = ObservacionPersonal.objects.get()
        self.assertEqual(observacion.parvulo, self.parvulo)
        self.assertEqual(observacion.registrado_por, self.docente)
        self.assertEqual(observacion.gravedad, 'MEDIA')
        self.assertEqual(str(observacion.hora), '10:30:00')

        ficha = self.client.get(reverse('docente:ficha_parvulo', args=[self.parvulo.pk]))
        self.assertEqual(ficha.status_code, 200)
        self.assertContains(ficha, 'Historial de observaciones personales')
        self.assertContains(ficha, 'Se aisló durante el juego.')
        self.assertContains(ficha, 'Acompañarlo en grupos pequeños.')

    def test_la_ficha_del_docente_ofrece_el_boton_de_observacion(self):
        ficha = self.client.get(reverse('docente:ficha_parvulo', args=[self.parvulo.pk]))
        self.assertContains(
            ficha,
            reverse('docente:registrar_observacion', args=[self.parvulo.pk]),
        )

    def test_el_formulario_exige_descripcion_y_gravedad(self):
        form = ObservacionPersonalForm(data={
            'fecha': '2026-11-25',
            'hora': '10:30',
            'gravedad': '',
            'descripcion': '',
            'sugerencia': '',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('gravedad', form.errors)
        self.assertIn('descripcion', form.errors)

    def test_la_ficha_muestra_la_informacion_del_apoderado(self):
        InformacionImportante.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.apoderado,
            fecha=date(2026, 11, 24),
            hora='18:15',
            asunto='Cambio de medicación',
            descripcion='Tomar el medicamento después del almuerzo.',
        )

        ficha = self.client.get(reverse('docente:ficha_parvulo', args=[self.parvulo.pk]))

        self.assertEqual(ficha.status_code, 200)
        self.assertContains(ficha, 'Información importante del apoderado')
        self.assertContains(ficha, 'Cambio de medicación')
        self.assertContains(ficha, 'Tomar el medicamento después del almuerzo.')


class PerfilDocenteTest(TestCase):
    """El docente actualiza sus datos sin cambiar RUN ni rol."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='30303030-4',
            rut='30303030-4',
            first_name='Ana',
            last_name='Docente',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.client.force_login(self.docente)

    def test_actualiza_nombres_y_contacto(self):
        respuesta = self.client.post(reverse('docente:perfil'), {
            'first_name': 'Anita',
            'last_name': 'Educadora',
            'email': 'anita@correo.cl',
            'telefono': '+56911112222',
            'password1': '',
            'password2': '',
        })
        self.assertEqual(respuesta.status_code, 302)
        self.docente.refresh_from_db()
        self.assertEqual(self.docente.first_name, 'Anita')
        self.assertEqual(self.docente.rol, Usuario.Roles.DOCENTE)
        self.assertEqual(self.docente.rut, '30303030-4')
        self.assertTrue(self.docente.check_password('ClaveSegura123!'))

    def test_rechaza_contrasenas_que_no_coinciden(self):
        form = PerfilDocenteForm(
            data={
                'first_name': 'Ana',
                'last_name': 'Docente',
                'email': 'ana@correo.cl',
                'password1': 'ClaveNueva123!',
                'password2': 'OtraClave123!',
            },
            instance=self.docente,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('password2', form.errors)


class PeriodosDocenteTest(TestCase):
    """El docente consulta un período pero siempre registra en el activo."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente-periodos',
            rut='40404040-4',
            rol=Usuario.Roles.DOCENTE,
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Usuario.Salas.SALA_3,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='41414141-4',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.parvulo = Parvulo.objects.create(
            rut='42424242-4',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Usuario.Salas.SALA_3,
            apoderado_titular=self.apoderado,
        )
        self.activo = periodo_activo()
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)
        self.client.force_login(self.docente)

    def test_la_ficha_separa_novedades_y_observaciones_por_periodo(self):
        """El historial de la ficha solo muestra lo que corresponde al período."""
        Novedad.objects.create(
            parvulo=self.parvulo,
            categoria=Novedad.Categorias.ALIMENTACION,
            observaciones='Novedad del primer semestre.',
            registrado_por=self.docente,
            periodo=self.historico,
        )
        ObservacionPersonal.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.docente,
            gravedad=ObservacionPersonal.Gravedades.MEDIA,
            descripcion='Observación del segundo semestre.',
            periodo=self.activo,
        )
        url = reverse('docente:ficha_parvulo', args=[self.parvulo.pk])

        pasado = self.client.get(url, {'periodo': self.historico.pk})
        presente = self.client.get(url, {'periodo': self.activo.pk})

        self.assertEqual(len(pasado.context['novedades']), 1)
        self.assertEqual(len(pasado.context['observaciones_personales']), 0)
        self.assertEqual(len(presente.context['novedades']), 0)
        self.assertEqual(len(presente.context['observaciones_personales']), 1)

    def test_las_novedades_y_observaciones_nuevas_van_al_periodo_activo(self):
        """Aunque se esté revisando 2026-1, las altas quedan en 2026-2."""
        consulta = f'?periodo={self.historico.pk}'
        url_novedad = reverse('docente:registrar_actividad') + consulta
        url_observacion = (
            reverse('docente:registrar_observacion', args=[self.parvulo.pk]) + consulta
        )

        respuesta_novedad = self.client.post(url_novedad, {
            'parvulo': self.parvulo.pk,
            'categoria': Novedad.Categorias.CONDUCTA,
            'observaciones': 'Novedad nueva.',
        })
        respuesta_observacion = self.client.post(url_observacion, {
            'fecha': '2026-11-26',
            'hora': '10:30',
            'gravedad': ObservacionPersonal.Gravedades.BAJA,
            'descripcion': 'Observación nueva.',
            'sugerencia': '',
        })

        self.assertEqual(respuesta_novedad.status_code, 302)
        self.assertEqual(respuesta_observacion.status_code, 302)
        self.assertEqual(Novedad.objects.get().periodo, self.activo)
        self.assertEqual(ObservacionPersonal.objects.get().periodo, self.activo)
        self.assertIn(f'periodo={self.historico.pk}', respuesta_novedad.url)
        self.assertIn(f'periodo={self.historico.pk}', respuesta_observacion.url)

    def test_la_asistencia_marcada_respeta_el_periodo_consultado(self):
        """Los estados de "Mi sala" son los del período elegido, sin mezclar."""
        url = reverse('docente:mi_sala')
        filtros = {'nivel': Parvulo.Niveles.NIVEL_MEDIO, 'sala': Usuario.Salas.SALA_3}
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            hora_ingreso='09:00',
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            periodo=self.historico,
        )

        pasado = self.client.get(url, {**filtros, 'periodo': self.historico.pk})
        presente = self.client.get(url, {**filtros, 'periodo': self.activo.pk})

        self.assertTrue(pasado.context['filas'][0]['presente'])
        self.assertFalse(presente.context['filas'][0]['presente'])

    def test_el_marcaje_nuevo_se_guarda_en_el_periodo_activo(self):
        """El POST de asistencia ignora el período histórico que se está viendo."""
        url = reverse('docente:mi_sala')
        consulta = (
            f'?periodo={self.historico.pk}'
            f'&nivel={Parvulo.Niveles.NIVEL_MEDIO}&sala={Usuario.Salas.SALA_3}'
        )

        respuesta = self.client.post(url + consulta, {'presentes': [self.parvulo.pk]})

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Asistencia.objects.get().periodo, self.activo)
        self.assertIn(f'periodo={self.historico.pk}', respuesta.url)
