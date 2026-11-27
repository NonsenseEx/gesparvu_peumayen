from datetime import date, time, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from administrador.models import Sala, EventoAuditoria, PeriodoEscolar, Usuario, periodo_activo
from apoderado.models import Apoderado

from .bloques import bloque_para_hora, nota_fuera_de_horario
from .forms import ObservacionPersonalForm, PerfilDocenteForm
from .models import (
    Asistencia,
    BloqueAsistencia,
    InformacionImportante,
    LoteAsistencia,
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
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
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
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_7),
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
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_1),
            apoderado_titular=self.apoderado,
        )
        self.en_sala_b = Parvulo.objects.create(
            rut='77778888-9',
            nombre='Bruno',
            apellido='Ruiz',
            fecha_nacimiento=date(2021, 4, 1),
            sala_nivel=Parvulo.Niveles.SALA_CUNA,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_2),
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

    def test_la_sala_asignada_solo_preselecciona_y_no_restringe(self):
        self.docente.sala = Sala.objects.get(pk=Usuario.Salas.SALA_1)
        self.docente.save(update_fields=['sala'])

        sin_parametro = self.client.get(reverse('docente:mi_sala'))
        self.assertEqual(
            sin_parametro.context['sala_seleccionada'], Usuario.Salas.SALA_1
        )
        self.assertEqual(
            [fila['parvulo'] for fila in sin_parametro.context['filas']],
            [self.en_sala_a],
        )

        otra_sala = self.client.get(
            reverse('docente:mi_sala'), {'sala': Usuario.Salas.SALA_2}
        )
        self.assertEqual(otra_sala.context['sala_seleccionada'], Usuario.Salas.SALA_2)
        self.assertEqual(
            [fila['parvulo'] for fila in otra_sala.context['filas']],
            [self.en_sala_b],
        )

    def test_los_parvulos_egresados_no_aparecen_en_el_marcaje(self):
        self.en_sala_a.activo = False
        self.en_sala_a.save(update_fields=['activo'])

        respuesta = self.client.get(
            self.url,
            {'nivel': Parvulo.Niveles.SALA_CUNA, 'sala': Usuario.Salas.SALA_1},
        )

        self.assertEqual(respuesta.context['filas'], [])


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
            [s['etiqueta_nivel'] for s in tarjetas],
            ['Sala Cuna'] * 2 + ['Nivel Medio'] * 4 + ['Transición'] * 4,
        )

    def test_filtrar_por_nivel_muestra_solo_las_salas_correspondientes(self):
        respuesta = self.client.get(
            reverse('docente:mi_sala'),
            {'nivel': Parvulo.Niveles.NIVEL_MEDIO},
        )

        # Las 10 tarjetas se renderizan siempre: el nivel solo oculta en el
        # navegador, para que se pueda cambiar de sala tras abrir una.
        self.assertEqual(
            [s['numero'] for s in respuesta.context['salas']],
            [str(numero) for numero in range(1, 11)],
        )
        self.assertEqual(
            [s['nivel'] for s in respuesta.context['salas'] if s['nivel'] == Parvulo.Niveles.NIVEL_MEDIO],
            [Parvulo.Niveles.NIVEL_MEDIO] * 4,
        )
        self.assertContains(respuesta, 'onchange="filtrarSalasPorNivel()"')
        self.assertContains(respuesta, 'data-nivel="NIVEL_MEDIO"')
        self.assertNotContains(respuesta, 'name="sala"')
        self.assertNotContains(respuesta, 'Filtrar</button>')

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
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_8),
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
        self.assertContains(ficha, 'Anotaciones de la ficha')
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
    """El docente trabaja siempre en el período activo, sin selector ni consultas pasadas."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente-periodos',
            rut='40404040-4',
            rol=Usuario.Roles.DOCENTE,
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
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
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.apoderado,
        )
        self.activo = periodo_activo()
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)
        self.client.force_login(self.docente)

    def test_la_ficha_solo_muestra_la_informacion_del_periodo_activo(self):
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

        respuesta = self.client.get(url, {'periodo': self.historico.pk})

        self.assertEqual(respuesta.context['periodo_seleccionado'], self.activo)
        self.assertEqual(len(respuesta.context['novedades']), 0)
        self.assertEqual(len(respuesta.context['observaciones_personales']), 1)

    def test_el_docente_no_tiene_selector_de_periodos(self):
        respuesta = self.client.get(reverse('docente:mi_sala'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'id="periodoSelector"')
        self.assertEqual(respuesta.context['periodos_disponibles'], [])
        self.assertEqual(respuesta.context['periodo_actual'], self.activo)
        self.assertEqual(respuesta.context['periodo_seleccionado'], self.activo)

    def test_las_novedades_y_observaciones_nuevas_van_al_periodo_activo(self):
        url_novedad = reverse('docente:registrar_actividad')
        url_observacion = reverse(
            'docente:registrar_observacion', args=[self.parvulo.pk]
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

    def test_la_asistencia_marcada_ignora_el_periodo_del_get(self):
        """Los estados de "Mi sala" siempre son los del período activo."""
        url = reverse('docente:mi_sala')
        filtros = {'nivel': Parvulo.Niveles.NIVEL_MEDIO, 'sala': Usuario.Salas.SALA_3}
        otra_fecha = timezone.localdate() - timedelta(days=1)
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=otra_fecha,
            hora_ingreso='09:00',
            estado=Asistencia.EstadosAsistencia.AUSENTE,
            periodo=self.historico,
        )
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            hora_ingreso='09:00',
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            periodo=self.activo,
        )

        respuesta = self.client.get(url, {**filtros, 'periodo': self.historico.pk})

        self.assertTrue(respuesta.context['filas'][0]['presente'])

    def test_el_marcaje_nuevo_se_guarda_en_el_periodo_activo(self):
        """El POST de asistencia ignora el período histórico que se intenta enviar."""
        url = reverse('docente:mi_sala')

        respuesta = self.client.post(url + '?periodo=' + str(self.historico.pk), {
            'nivel': Parvulo.Niveles.NIVEL_MEDIO,
            'sala': Usuario.Salas.SALA_3,
            'presentes': [self.parvulo.pk],
        })

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Asistencia.objects.get().periodo, self.activo)
        self.assertNotIn(f'periodo={self.historico.pk}', respuesta.url)

    def test_el_docente_no_puede_forzar_el_periodo_por_sesion(self):
        sesion = self.client.session
        sesion['periodo_escolar_id'] = self.historico.pk
        sesion.save()

        respuesta = self.client.get(reverse('docente:mi_sala'))

        self.assertEqual(respuesta.context['periodo_seleccionado'], self.activo)
        self.assertNotIn('periodo_escolar_id', self.client.session)


class AsistenciaMasivaYDeshacerTest(TestCase):
    """El marcaje por sala/fecha guarda un snapshot que permite deshacerlo."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente-lote',
            rut='50505050-5',
            rol=Usuario.Roles.DOCENTE,
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            password='ClaveSegura123!',
        )
        self.otro_docente = Usuario.objects.create_user(
            username='docente-lote-otro',
            rut='51515151-5',
            rol=Usuario.Roles.DOCENTE,
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='52525252-5',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.parvulo_a = Parvulo.objects.create(
            rut='53535353-5',
            nombre='Nina',
            apellido='Ruiz',
            fecha_nacimiento=date(2020, 3, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.apoderado,
        )
        self.parvulo_b = Parvulo.objects.create(
            rut='54545454-5',
            nombre='Bruno',
            apellido='Ruiz',
            fecha_nacimiento=date(2020, 4, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.apoderado,
        )
        self.activo = periodo_activo()
        self.hoy = timezone.localdate()
        self.url = reverse('docente:mi_sala')
        self.filtros = {
            'nivel': Parvulo.Niveles.NIVEL_MEDIO,
            'sala': Usuario.Salas.SALA_3,
            'fecha': self.hoy.isoformat(),
        }
        self.client.force_login(self.docente)

    def test_el_marcaje_crea_un_lote_con_snapshot_y_auditoria(self):
        respuesta = self.client.post(
            self.url, {**self.filtros, 'presentes': [self.parvulo_a.pk]}
        )

        self.assertEqual(respuesta.status_code, 302)
        lote = LoteAsistencia.objects.get()
        self.assertEqual(lote.sala, Usuario.Salas.SALA_3)
        self.assertEqual(lote.fecha, self.hoy)
        self.assertEqual(lote.periodo, self.activo)
        self.assertEqual(lote.creado_por, self.docente)
        self.assertFalse(lote.deshecho)
        self.assertEqual(len(lote.cambios), 2)
        self.assertTrue(all(not cambio['existia'] for cambio in lote.cambios))
        self.assertEqual(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.ASISTENCIA_MASIVA
            ).count(),
            1,
        )
        marcadas = Asistencia.objects.filter(fecha=self.hoy)
        self.assertEqual(
            marcadas.filter(
                estado=Asistencia.EstadosAsistencia.PRESENTE
            ).count(),
            1,
        )
        self.assertTrue(
            all(
                registro.docente_responsable == self.docente
                for registro in marcadas
            )
        )

    def test_deshacer_restaura_la_asistencia_y_el_estado_previos(self):
        Asistencia.objects.create(
            parvulo=self.parvulo_a,
            fecha=self.hoy,
            hora_ingreso='08:15',
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            docente_responsable=self.docente,
            periodo=self.activo,
        )
        self.parvulo_a.estado_actual = Parvulo.Estados.PRESENTE
        self.parvulo_a.save(update_fields=['estado_actual'])
        self.client.post(self.url, {**self.filtros, 'presentes': [self.parvulo_b.pk]})
        lote = LoteAsistencia.objects.get()

        respuesta = self.client.post(
            reverse('docente:deshacer_asistencia', args=[lote.pk]),
            {'nivel': Parvulo.Niveles.NIVEL_MEDIO, 'periodo': self.activo.pk},
        )

        self.assertEqual(respuesta.status_code, 302)
        restaurada = Asistencia.objects.get(parvulo=self.parvulo_a, fecha=self.hoy)
        self.assertEqual(restaurada.estado, Asistencia.EstadosAsistencia.PRESENTE)
        self.assertEqual(str(restaurada.hora_ingreso), '08:15:00')
        self.assertEqual(restaurada.docente_responsable, self.docente)
        self.assertFalse(
            Asistencia.objects.filter(parvulo=self.parvulo_b, fecha=self.hoy).exists()
        )
        self.parvulo_a.refresh_from_db()
        self.parvulo_b.refresh_from_db()
        self.assertEqual(self.parvulo_a.estado_actual, Parvulo.Estados.PRESENTE)
        self.assertEqual(self.parvulo_b.estado_actual, Parvulo.Estados.AUSENTE)

        lote.refresh_from_db()
        self.assertTrue(lote.deshecho)
        self.assertEqual(lote.deshecho_por, self.docente)
        self.assertIsNotNone(lote.deshecho_en)
        self.assertEqual(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.DESHACER_ASISTENCIA
            ).count(),
            1,
        )

    def test_un_docente_no_puede_deshacer_el_lote_de_otro(self):
        self.client.post(self.url, {**self.filtros, 'presentes': [self.parvulo_a.pk]})
        lote = LoteAsistencia.objects.get()
        self.client.force_login(self.otro_docente)

        respuesta = self.client.post(
            reverse('docente:deshacer_asistencia', args=[lote.pk]), {}
        )

        self.assertEqual(respuesta.status_code, 403)
        lote.refresh_from_db()
        self.assertFalse(lote.deshecho)

    def test_una_fecha_futura_cae_a_hoy_y_advierte(self):
        respuesta = self.client.post(
            self.url,
            {
                **self.filtros,
                'fecha': '2099-01-01',
                'presentes': [self.parvulo_a.pk],
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            {a.fecha for a in Asistencia.objects.all()}, {self.hoy}
        )
        pagina = self.client.get(respuesta.url)
        self.assertContains(pagina, 'se registró con la fecha de hoy')

    def test_una_fecha_valida_del_periodo_se_respeta(self):
        fecha = self.activo.fecha_inicio

        respuesta = self.client.post(
            self.url,
            {**self.filtros, 'fecha': fecha.isoformat(),
             'presentes': [self.parvulo_a.pk]},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual({a.fecha for a in Asistencia.objects.all()}, {fecha})
        lote = LoteAsistencia.objects.get()
        self.assertEqual(lote.fecha, fecha)
        self.assertEqual(lote.periodo, self.activo)

    def test_la_fecha_elegida_viaja_en_las_tarjetas_de_salas(self):
        fecha = self.activo.fecha_inicio

        respuesta = self.client.get(self.url, {**self.filtros, 'fecha': fecha.isoformat()})

        self.assertEqual(respuesta.context['fecha'], fecha)
        self.assertTrue(all(
            f'fecha={fecha.isoformat()}' in tarjeta['url']
            for tarjeta in respuesta.context['salas']
        ))
        self.assertContains(respuesta, 'Abrir sala')


class AnotacionesDeLaFichaTest(TestCase):
    """Las anotaciones pueden retirarse con baja lógica y restaurarse."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente-anot',
            rut='60606060-6',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.admin = Usuario.objects.create_user(
            username='admin-anot',
            rut='61616161-6',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='62626262-6',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.parvulo = Parvulo.objects.create(
            rut='63636363-6',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.TRANSICION,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_7),
            apoderado_titular=self.apoderado,
        )
        self.activo = periodo_activo()
        self.ficha_url = reverse('docente:ficha_parvulo', args=[self.parvulo.pk])
        self.client.force_login(self.docente)

    def _crear_anotacion(self, descripcion='Anotación de prueba'):
        return ObservacionPersonal.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.docente,
            gravedad=ObservacionPersonal.Gravedades.MEDIA,
            descripcion=descripcion,
            fecha=date(2026, 11, 20),
            hora='10:30',
            periodo=self.activo,
        )

    def test_una_anotacion_nueva_queda_pendiente_de_acuse(self):
        anotacion = self._crear_anotacion()

        self.assertEqual(anotacion.estado, ObservacionPersonal.Estados.PENDIENTE)
        self.assertEqual(
            list(ObservacionPersonal.objects.visibles()), [anotacion]
        )

    def test_retirar_oculta_la_anotacion_y_deja_auditoria(self):
        anotacion = self._crear_anotacion('Texto que debe ocultarse')
        url = reverse('docente:retirar_observacion', args=[anotacion.pk])

        respuesta = self.client.post(url, {'motivo': 'Error de redacción'})

        self.assertEqual(respuesta.status_code, 302)
        anotacion.refresh_from_db()
        self.assertEqual(anotacion.estado, ObservacionPersonal.Estados.RETIRADA)
        self.assertEqual(anotacion.retirada_por, self.docente)
        self.assertEqual(anotacion.motivo_retiro, 'Error de redacción')
        self.assertIsNotNone(anotacion.retirada_en)
        self.assertEqual(
            list(ObservacionPersonal.objects.visibles()), []
        )
        ficha = self.client.get(self.ficha_url)
        self.assertNotContains(ficha, 'Texto que debe ocultarse')
        self.assertContains(ficha, 'Retirada por')
        self.assertEqual(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.RETIRAR_ANOTACION
            ).count(),
            1,
        )

    def test_retirar_sin_motivo_no_cambia_la_anotacion(self):
        anotacion = self._crear_anotacion()
        respuesta = self.client.post(
            reverse('docente:retirar_observacion', args=[anotacion.pk]),
            {'motivo': '   '},
        )

        self.assertEqual(respuesta.status_code, 302)
        anotacion.refresh_from_db()
        self.assertEqual(anotacion.estado, ObservacionPersonal.Estados.PENDIENTE)
        self.assertFalse(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.RETIRAR_ANOTACION
            ).exists()
        )

    def test_restaurar_devuelve_la_anotacion_a_la_ficha(self):
        anotacion = self._crear_anotacion('Texto restaurado')
        self.client.post(
            reverse('docente:retirar_observacion', args=[anotacion.pk]),
            {'motivo': 'Retiro temporal'},
        )

        respuesta = self.client.post(
            reverse('docente:restaurar_observacion', args=[anotacion.pk]), {}
        )

        self.assertEqual(respuesta.status_code, 302)
        anotacion.refresh_from_db()
        self.assertEqual(anotacion.estado, ObservacionPersonal.Estados.PENDIENTE)
        self.assertIsNone(anotacion.retirada_por)
        self.assertIsNone(anotacion.retirada_en)
        self.assertEqual(anotacion.motivo_retiro, '')
        self.assertEqual(
            list(ObservacionPersonal.objects.visibles()), [anotacion]
        )
        ficha = self.client.get(self.ficha_url)
        self.assertContains(ficha, 'Texto restaurado')
        self.assertEqual(
            EventoAuditoria.objects.filter(
                accion=EventoAuditoria.Acciones.RESTAURAR_ANOTACION
            ).count(),
            1,
        )

    def test_el_administrador_tambien_puede_retirar_anotaciones(self):
        anotacion = self._crear_anotacion()
        self.client.force_login(self.admin)

        respuesta = self.client.post(
            reverse('docente:retirar_observacion', args=[anotacion.pk]),
            {'motivo': 'Solicitud de la familia'},
        )

        self.assertEqual(respuesta.status_code, 302)
        anotacion.refresh_from_db()
        self.assertEqual(anotacion.retirada_por, self.admin)


class BloquesHorariosYModalTest(TestCase):
    """Bloques de una hora, modal de sala y botón guardar/actualizar."""

    def setUp(self):
        self.docente = Usuario.objects.create_user(
            username='docente-bloques',
            rut='70707070-7',
            rol=Usuario.Roles.DOCENTE,
            password='ClaveSegura123!',
        )
        self.apoderado = Apoderado.objects.create(
            rut='71717171-7',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.parvulo_a = Parvulo.objects.create(
            rut='72727272-7',
            nombre='Nina',
            apellido='Ruiz',
            fecha_nacimiento=date(2020, 3, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.apoderado,
        )
        self.parvulo_b = Parvulo.objects.create(
            rut='73737373-7',
            nombre='Bruno',
            apellido='Ruiz',
            fecha_nacimiento=date(2020, 4, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.apoderado,
        )
        self.activo = periodo_activo()
        # Fecha pasada del período activo: permite usar cualquier bloque sin
        # depender de la hora a la que se ejecuten las pruebas.
        self.hoy = self.activo.fecha_inicio
        self.url = reverse('docente:mi_sala')
        self.filtros = {
            'nivel': Parvulo.Niveles.NIVEL_MEDIO,
            'sala': Usuario.Salas.SALA_3,
            'fecha': self.hoy.isoformat(),
        }
        self.bloques = list(BloqueAsistencia.objects.all())
        self.manana = BloqueAsistencia.objects.get(codigo='M0809')
        self.tarde = BloqueAsistencia.objects.get(codigo='T1516')
        self.client.force_login(self.docente)

    def test_los_bloques_son_cinco_matutinos_y_cuatro_vespertinos(self):
        self.assertEqual(
            BloqueAsistencia.objects.filter(
                tipo=BloqueAsistencia.Tipos.MATUTINO
            ).count(),
            5,
        )
        self.assertEqual(
            BloqueAsistencia.objects.filter(
                tipo=BloqueAsistencia.Tipos.VESPERTINO
            ).count(),
            4,
        )
        self.assertEqual(
            [bloque.etiqueta for bloque in self.bloques],
            [
                '08:00 - 09:00', '09:00 - 10:00', '10:00 - 11:00',
                '11:00 - 12:00', '12:00 - 13:00', '14:00 - 15:00',
                '15:00 - 16:00', '16:00 - 17:00', '17:00 - 18:00',
            ],
        )

    def test_la_asignacion_por_hora_respeta_los_intervalos(self):
        casos = (
            (time(7, 30), 'M0809', False),
            (time(9, 30), 'M0910', False),
            (time(13, 42), 'M1213', True),
            (time(15, 10), 'T1516', False),
            (time(18, 30), 'T1718', False),
        )
        for hora, codigo, fuera_de_horario in casos:
            with self.subTest(hora=hora):
                bloque, aviso = bloque_para_hora(hora, self.bloques)
                self.assertEqual(bloque.codigo, codigo)
                self.assertEqual(aviso, fuera_de_horario)
        bloque, _ = bloque_para_hora(time(13, 42), self.bloques)
        self.assertIn('13:42', nota_fuera_de_horario(time(13, 42), bloque))

    def test_el_modal_se_abre_con_los_bloques_agrupados(self):
        respuesta = self.client.get(self.url, {**self.filtros, 'modal': 1})

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'id="modalSala"')
        self.assertContains(respuesta, '<optgroup label="Matutino">')
        self.assertContains(respuesta, '<optgroup label="Vespertino">')
        self.assertContains(respuesta, 'Guardar asistencia')
        self.assertNotContains(respuesta, 'Actualizar asistencia')

    def test_el_boton_cambia_a_actualizar_solo_en_el_bloque_registrado(self):
        Asistencia.objects.create(
            parvulo=self.parvulo_a,
            fecha=self.hoy,
            bloque=self.manana,
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            periodo=self.activo,
        )

        con_registro = self.client.get(
            self.url, {**self.filtros, 'bloque': self.manana.pk}
        )
        sin_registro = self.client.get(
            self.url, {**self.filtros, 'bloque': self.tarde.pk}
        )

        self.assertContains(con_registro, 'Actualizar asistencia')
        self.assertContains(sin_registro, 'Guardar asistencia')
        self.assertNotContains(sin_registro, 'Actualizar asistencia')

    def test_cada_bloque_guarda_su_propia_asistencia(self):
        self.client.post(self.url, {
            **self.filtros, 'bloque': self.manana.pk,
            'presentes': [self.parvulo_a.pk],
        })
        self.client.post(self.url, {
            **self.filtros, 'bloque': self.tarde.pk,
            'presentes': [self.parvulo_b.pk],
        })

        self.assertEqual(Asistencia.objects.count(), 4)
        self.assertEqual(
            Asistencia.objects.get(
                parvulo=self.parvulo_a, bloque=self.manana
            ).estado,
            Asistencia.EstadosAsistencia.PRESENTE,
        )
        self.assertEqual(
            Asistencia.objects.get(
                parvulo=self.parvulo_a, bloque=self.tarde
            ).estado,
            Asistencia.EstadosAsistencia.AUSENTE,
        )
        self.assertEqual(
            Asistencia.objects.get(
                parvulo=self.parvulo_b, bloque=self.tarde
            ).estado,
            Asistencia.EstadosAsistencia.PRESENTE,
        )
        self.assertTrue(
            all(
                registro.docente_responsable == self.docente
                for registro in Asistencia.objects.all()
            )
        )

    def test_deshacer_solo_afecta_el_bloque_del_lote(self):
        self.client.post(self.url, {
            **self.filtros, 'bloque': self.manana.pk,
            'presentes': [self.parvulo_a.pk],
        })
        self.client.post(self.url, {
            **self.filtros, 'bloque': self.tarde.pk,
            'presentes': [self.parvulo_b.pk],
        })
        lote = LoteAsistencia.objects.get(bloque=self.tarde)

        respuesta = self.client.post(
            reverse('docente:deshacer_asistencia', args=[lote.pk]),
            {'nivel': Parvulo.Niveles.NIVEL_MEDIO},
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(
            Asistencia.objects.filter(bloque=self.manana).count(), 2
        )
        self.assertFalse(
            Asistencia.objects.filter(bloque=self.tarde).exists()
        )
        self.parvulo_b.refresh_from_db()
        self.assertEqual(self.parvulo_b.estado_actual, Parvulo.Estados.AUSENTE)
        self.parvulo_a.refresh_from_db()
        self.assertEqual(self.parvulo_a.estado_actual, Parvulo.Estados.PRESENTE)
        self.assertIn(f'bloque={self.tarde.pk}', respuesta.url)

    def test_un_bloque_futuro_se_corrige_al_ultimo_disponible(self):
        permitidos = self.bloques[:2]
        with patch(
            'docente.views.bloques_permitidos', return_value=permitidos
        ):
            respuesta = self.client.get(
                self.url, {**self.filtros, 'bloque': self.tarde.pk}
            )

        self.assertTrue(respuesta.context['bloque_invalido'])
        self.assertEqual(
            respuesta.context['bloque_seleccionado'].codigo, 'M0910'
        )
        self.assertContains(
            respuesta, 'El bloque elegido aún no ha comenzado'
        )
