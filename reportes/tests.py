from datetime import date
from io import BytesIO

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from administrador.models import Sala, PeriodoEscolar, Usuario, periodo_activo
from apoderado.models import Apoderado
from docente.models import (
    Asistencia,
    BloqueAsistencia,
    InformacionImportante,
    Novedad,
    ObservacionPersonal,
    Parvulo,
)
from recepcion.models import Retiro


class ReportesYExportacionTest(TestCase):
    """E2: reportes, Excel y ficha imprimible, solo para administración."""

    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='admin-reportes',
            rut='21212121-1',
            rol=Usuario.Roles.ADMINISTRADOR,
            password='ClaveSegura123!',
        )
        self.docente = Usuario.objects.create_user(
            username='docente-reportes',
            rut='22222222-2',
            rol=Usuario.Roles.DOCENTE,
            first_name='Ana',
            last_name='Docente',
            password='ClaveSegura123!',
        )
        usuario_apoderado = Usuario.objects.create_user(
            username='apoderado-reportes',
            rut='23232323-3',
            rol=Usuario.Roles.APODERADO,
            password='ClaveSegura123!',
        )
        self.titular = Apoderado.objects.create(
            usuario=usuario_apoderado,
            rut='23232323-3',
            nombres='Ana',
            apellidos='Pérez',
            telefono_contacto='+56911111111',
        )
        self.autorizado = Apoderado.objects.create(
            rut='24242424-4',
            nombres='Renata',
            apellidos='Soto',
            telefono_contacto='+56922222222',
            es_titular=False,
        )
        self.parvulo = Parvulo.objects.create(
            rut='25252525-5',
            nombre='Luis',
            apellido='Gómez',
            fecha_nacimiento=date(2020, 5, 1),
            sala_nivel=Parvulo.Niveles.NIVEL_MEDIO,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_3),
            apoderado_titular=self.titular,
            detalles_medicos='Alergia a los frutos secos',
        )
        self.otro = Parvulo.objects.create(
            rut='26262626-6',
            nombre='Carmen',
            apellido='López',
            fecha_nacimiento=date(2021, 2, 3),
            sala_nivel=Parvulo.Niveles.TRANSICION,
            sala=Sala.objects.get(pk=Usuario.Salas.SALA_7),
            apoderado_titular=self.titular,
        )
        self.activo = periodo_activo()
        self.historico = PeriodoEscolar.objects.get(anio=2026, semestre=1)

        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=timezone.localdate(),
            estado=Asistencia.EstadosAsistencia.PRESENTE,
            docente_responsable=self.docente,
            bloque=BloqueAsistencia.objects.get(codigo='M0809'),
            periodo=self.activo,
        )
        Asistencia.objects.create(
            parvulo=self.otro,
            fecha=timezone.localdate(),
            estado=Asistencia.EstadosAsistencia.AUSENTE,
            periodo=self.activo,
        )
        Asistencia.objects.create(
            parvulo=self.parvulo,
            fecha=date(2026, 3, 10),
            estado=Asistencia.EstadosAsistencia.AUSENTE,
            periodo=self.historico,
        )

        for apoderado, parvulo, periodo in (
            (self.titular, self.parvulo, self.activo),
            (self.autorizado, self.otro, self.activo),
            (self.titular, self.parvulo, self.historico),
        ):
            Retiro.objects.create(
                parvulo=parvulo,
                retirado_por=apoderado,
                recepcionista=self.admin,
                firma_digital='firmas/prueba.png',
                hash_firma='abc',
                periodo=periodo,
            )

        ObservacionPersonal.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.docente,
            fecha=timezone.localdate(),
            gravedad=ObservacionPersonal.Gravedades.ALTA,
            descripcion='Observación actual',
            sugerencia='Seguimiento diario.',
            periodo=self.activo,
        )
        ObservacionPersonal.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.docente,
            fecha=date(2026, 3, 10),
            gravedad=ObservacionPersonal.Gravedades.BAJA,
            descripcion='Observación histórica',
            periodo=self.historico,
        )

        Novedad.objects.create(
            parvulo=self.parvulo,
            categoria=Novedad.Categorias.SALUD,
            observaciones='Novedad de la jornada',
            registrado_por=self.docente,
            periodo=self.activo,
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
            fecha=date(2026, 3, 11),
            asunto='Alergias',
            descripcion='Historial de alergias.',
            periodo=self.historico,
        )

    def _descargar(self, datos=None):
        self.client.force_login(self.admin)
        return self.client.get(reverse('reportes:exportar_excel'), datos or {})

    def _libro(self, datos=None):
        return load_workbook(BytesIO(self._descargar(datos).content))

    def test_el_admin_ve_el_modulo_y_el_acceso_en_el_menu(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('reportes:reportes'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'admin-page-head')
        self.assertContains(respuesta, reverse('reportes:exportar_excel'))
        self.assertContains(respuesta, reverse('reportes:reportes'))

    def test_un_docente_no_puede_abrir_reportes(self):
        self.client.force_login(self.docente)

        respuesta = self.client.get(reverse('reportes:reportes'))

        self.assertEqual(respuesta.status_code, 403)

    def test_un_apoderado_no_puede_descargar_el_excel(self):
        self.client.force_login(self.titular.usuario)

        respuesta = self.client.get(reverse('reportes:exportar_excel'))

        self.assertEqual(respuesta.status_code, 403)

    def test_los_filtros_reducen_la_vista_previa(self):
        self.client.force_login(self.admin)

        pasado = self.client.get(
            reverse('reportes:reportes'),
            {'periodo': self.historico.pk, 'sala': Usuario.Salas.SALA_3},
        )
        resumen = pasado.context['resumen']

        self.assertEqual(pasado.status_code, 200)
        self.assertEqual(resumen['asistencias'], 1)
        self.assertEqual(resumen['retiros'], 1)
        self.assertEqual(resumen['observaciones'], 1)
        self.assertEqual(resumen['titulares'], 1)
        self.assertEqual(resumen['autorizados'], 0)

        otra_sala = self.client.get(
            reverse('reportes:reportes'),
            {'periodo': self.historico.pk, 'sala': Usuario.Salas.SALA_7},
        )
        self.assertEqual(otra_sala.context['resumen']['asistencias'], 0)

        hoy = timezone.localdate().isoformat()
        con_fechas = self.client.get(
            reverse('reportes:reportes'),
            {
                'periodo': self.activo.pk,
                'desde': hoy,
                'hasta': hoy,
                'sala': Usuario.Salas.SALA_3,
            },
        )
        self.assertEqual(con_fechas.context['resumen']['asistencias'], 1)
        self.assertEqual(con_fechas.context['resumen']['retiros'], 1)
        self.assertEqual(con_fechas.context['resumen']['observaciones'], 1)

    def test_una_fecha_invalida_se_ignora(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('reportes:reportes'),
            {'periodo': self.activo.pk, 'desde': 'no-es-una-fecha'},
        )

        self.assertEqual(respuesta.context['resumen']['asistencias'], 2)
        self.assertEqual(respuesta.context['filtros']['desde'], None)

    def test_la_descarga_es_un_xlsx_con_tres_hojas(self):
        respuesta = self._descargar({'periodo': self.activo.pk})

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('spreadsheetml.sheet', respuesta['Content-Type'])
        self.assertIn('attachment', respuesta['Content-Disposition'])
        self.assertIn('gesparvu_reporte_2026_s2.xlsx', respuesta['Content-Disposition'])
        self.assertEqual(
            self._libro({'periodo': self.activo.pk}).sheetnames,
            ['Asistencia', 'Retiros', 'Observaciones'],
        )

    def test_el_excel_solo_incluye_el_periodo_elegido(self):
        actual = self._libro({'periodo': self.activo.pk})
        historico = self._libro({'periodo': self.historico.pk})

        self.assertEqual(actual['Asistencia'].max_row, 3)
        self.assertEqual(actual['Retiros'].max_row, 3)
        self.assertEqual(historico['Asistencia'].max_row, 2)
        self.assertEqual(historico['Retiros'].max_row, 2)
        self.assertEqual(historico['Observaciones'].max_row, 2)
        self.assertEqual(actual['Asistencia']['G1'].value, 'Confirmada por')
        self.assertEqual(actual['Asistencia']['G2'].value, self.docente.get_full_name())
        self.assertEqual(actual['Asistencia']['H2'].value, '2026 · 2° semestre')
        self.assertEqual(historico['Asistencia']['H2'].value, '2026 · 1° semestre')

    def test_el_excel_detalla_el_bloque_y_el_tipo_de_horario(self):
        libro = self._libro({'periodo': self.activo.pk})
        hoja = libro['Asistencia']
        manana = BloqueAsistencia.objects.get(codigo='M0809')

        self.assertEqual(hoja['I1'].value, 'Bloque')
        self.assertEqual(hoja['J1'].value, 'Tipo de horario')
        filas = {
            fila[0]: fila for fila in hoja.iter_rows(min_row=2, values_only=True)
        }
        fila = filas[f'{self.parvulo.nombre} {self.parvulo.apellido}']
        self.assertEqual(fila[8], manana.etiqueta)
        self.assertEqual(fila[9], 'Matutino')

    def test_el_excel_respeta_la_sala_y_el_rango_de_fechas(self):
        libro = self._libro(
            {
                'periodo': self.activo.pk,
                'sala': Usuario.Salas.SALA_3,
                'desde': '2026-01-01',
                'hasta': timezone.localdate().isoformat(),
            }
        )

        self.assertEqual(libro['Asistencia'].max_row, 2)
        self.assertEqual(libro['Retiros'].max_row, 2)
        self.assertEqual(libro['Observaciones'].max_row, 2)
        self.assertEqual(libro['Retiros']['F2'].value, 'Titular')
        self.assertEqual(libro['Observaciones']['F2'].value, 'Alta')

    def test_la_ficha_imprimible_muestra_los_datos_y_el_periodo(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('reportes:parvulo_imprimir', args=[self.parvulo.pk]),
            {'periodo': self.activo.pk},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'Luis Gómez')
        self.assertContains(respuesta, 'Alergia a los frutos secos')
        self.assertContains(respuesta, 'Novedad de la jornada')
        self.assertContains(respuesta, 'Observación actual')
        self.assertContains(respuesta, 'Vacunas')
        self.assertContains(respuesta, '@media print')
        self.assertContains(respuesta, 'window.print()')
        self.assertNotContains(respuesta, 'Historial de alergias.')

    def test_el_excel_y_la_ficha_excluyen_anotaciones_retiradas(self):
        ObservacionPersonal.objects.create(
            parvulo=self.parvulo,
            registrado_por=self.docente,
            fecha=timezone.localdate(),
            gravedad=ObservacionPersonal.Gravedades.CRITICA,
            descripcion='Anotación retirada que no debe aparecer',
            estado=ObservacionPersonal.Estados.RETIRADA,
            periodo=self.activo,
        )
        visible = ObservacionPersonal.objects.get(descripcion='Observación actual')
        visible.estado = ObservacionPersonal.Estados.ACUSADA
        visible.acusada_por = self.titular
        visible.acusada_en = timezone.now()
        visible.save(update_fields=['estado', 'acusada_por', 'acusada_en'])

        libro = self._libro({'periodo': self.activo.pk})
        hoja = libro['Observaciones']
        valores = [
            valor
            for fila in hoja.iter_rows(min_row=2, values_only=True)
            for valor in fila
        ]

        self.assertEqual(hoja.max_row, 2)
        self.assertNotIn('Anotación retirada que no debe aparecer', valores)
        self.assertEqual(hoja['I2'].value, 'Acusada por el titular')
        self.assertEqual(hoja['J2'].value, 'Ana Pérez')
        self.assertIsNotNone(hoja['K2'].value)

        self.client.force_login(self.admin)
        respuesta = self.client.get(
            reverse('reportes:reportes'), {'periodo': self.activo.pk}
        )
        self.assertEqual(respuesta.context['resumen']['observaciones'], 1)

        ficha = self.client.get(
            reverse('reportes:parvulo_imprimir', args=[self.parvulo.pk]),
            {'periodo': self.activo.pk},
        )
        self.assertNotContains(ficha, 'Anotación retirada que no debe aparecer')
        self.assertContains(ficha, 'Acusada por el titular')

    def test_un_docente_no_puede_imprimir_la_ficha(self):
        self.client.force_login(self.docente)

        respuesta = self.client.get(
            reverse('reportes:parvulo_imprimir', args=[self.parvulo.pk])
        )

        self.assertEqual(respuesta.status_code, 403)

    def test_una_ficha_inexistente_devuelve_404(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(
            reverse('reportes:parvulo_imprimir', args=[999999])
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_el_listado_de_parvulos_ofrece_la_ficha_imprimible(self):
        self.client.force_login(self.admin)

        respuesta = self.client.get(reverse('administrador:parvulos'))

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta,
            reverse('reportes:parvulo_imprimir', args=[self.parvulo.pk]),
        )
        self.assertContains(respuesta, f'periodo={self.activo.pk}')
