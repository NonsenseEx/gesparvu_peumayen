"""Servicios de reportes: filtros compartidos, consultas y exportación Excel."""
from io import BytesIO

from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from administrador.models import salas_choices
from administrador.periodos import resolver_periodo
from docente.models import Asistencia, InformacionImportante, ObservacionPersonal
from recepcion.models import Retiro


def obtener_filtros(request):
    """Normaliza los filtros GET; las fechas inválidas se ignoran."""
    desde_texto = (request.GET.get('desde') or '').strip()
    hasta_texto = (request.GET.get('hasta') or '').strip()
    sala = (request.GET.get('sala') or '').strip()
    return {
        'periodo': resolver_periodo(request),
        'desde_texto': desde_texto,
        'hasta_texto': hasta_texto,
        'desde': parse_date(desde_texto),
        'hasta': parse_date(hasta_texto),
        'sala': sala if sala in dict(salas_choices()) else '',
    }


def _del_periodo(consulta, filtros):
    periodo = filtros['periodo']
    return consulta.filter(periodo=periodo) if periodo is not None else consulta


def _entre_fechas(consulta, filtros, campo):
    if filtros['desde']:
        consulta = consulta.filter(**{f'{campo}__gte': filtros['desde']})
    if filtros['hasta']:
        consulta = consulta.filter(**{f'{campo}__lte': filtros['hasta']})
    return consulta


def _filtrar_por_sala(consulta, filtros):
    """Usa la sala congelada y, para datos antiguos, la sala vigente."""
    sala = filtros['sala']
    if not sala:
        return consulta
    return consulta.filter(Q(sala=sala) | Q(sala='', parvulo__sala=sala))


def consultar_asistencia(filtros):
    """Asistencia del período con fecha real de cada registro."""
    consulta = Asistencia.objects.select_related(
        'parvulo', 'docente_responsable', 'periodo', 'bloque'
    )
    consulta = _del_periodo(consulta, filtros)
    consulta = _entre_fechas(consulta, filtros, 'fecha')
    consulta = _filtrar_por_sala(consulta, filtros)
    return consulta.order_by(
        'fecha', 'parvulo__apellido', 'parvulo__nombre', 'bloque__orden'
    )


def consultar_retiros(filtros):
    """Retiros del período, con el tipo de apoderado que los ejecutó."""
    consulta = Retiro.objects.select_related('parvulo', 'retirado_por', 'periodo')
    consulta = _del_periodo(consulta, filtros)
    consulta = _entre_fechas(consulta, filtros, 'fecha_hora__date')
    consulta = _filtrar_por_sala(consulta, filtros)
    return consulta.order_by('-fecha_hora')


def consultar_observaciones(filtros):
    """Historial de observaciones personales del período."""
    consulta = ObservacionPersonal.objects.visibles().select_related(
        'parvulo', 'registrado_por', 'acusada_por', 'periodo'
    )
    consulta = _del_periodo(consulta, filtros)
    consulta = _entre_fechas(consulta, filtros, 'fecha')
    consulta = _filtrar_por_sala(consulta, filtros)
    return consulta.order_by('-fecha', '-hora', '-creado')


def resumen_para_vista(filtros):
    """Cifras para la vista previa; usa las mismas consultas del Excel."""
    retiros = consultar_retiros(filtros)
    return {
        'asistencias': consultar_asistencia(filtros).count(),
        'presentes': consultar_asistencia(filtros).filter(
            estado=Asistencia.EstadosAsistencia.PRESENTE
        ).count(),
        'retiros': retiros.count(),
        'titulares': retiros.filter(retirado_por__es_titular=True).count(),
        'autorizados': retiros.filter(retirado_por__es_titular=False).count(),
        'observaciones': consultar_observaciones(filtros).count(),
        'informaciones': _del_periodo(
            InformacionImportante.objects.all(), filtros
        ).count(),
    }


def _etiqueta_periodo(registro):
    return registro.periodo.etiqueta if registro.periodo_id else 'Sin período'


def _sala_en(registro, etiquetas):
    """Muestra la sala guardada en el registro, no la sala actual del párvulo."""
    if registro.sala:
        return etiquetas.get(registro.sala, registro.sala)
    return registro.parvulo.get_sala_display


def _escribir_hoja(hoja, encabezados, filas):
    """Escribe encabezado, filas, filtro, congelación y anchos de columna."""
    hoja.append(encabezados)
    for celda in hoja[1]:
        celda.font = Font(bold=True)
    for fila in filas:
        hoja.append(fila)

    anchos = [len(str(encabezado)) + 2 for encabezado in encabezados]
    for fila in hoja.iter_rows(min_row=2, values_only=True):
        for indice, valor in enumerate(fila):
            if valor is not None:
                anchos[indice] = max(anchos[indice], min(len(str(valor)) + 2, 45))
    for indice, ancho in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(indice)].width = ancho

    hoja.freeze_panes = 'A2'
    hoja.auto_filter.ref = hoja.dimensions


def generar_excel(filtros):
    """Devuelve un .xlsx en memoria con tres hojas, sin archivos temporales."""
    libro = Workbook()
    etiquetas_sala = dict(salas_choices())
    asistencia = libro.active
    asistencia.title = 'Asistencia'
    _escribir_hoja(
        asistencia,
        [
            'Párvulo', 'RUN', 'Sala', 'Fecha', 'Estado', 'Justificación',
            'Confirmada por', 'Período', 'Bloque', 'Tipo de horario',
        ],
        [
            [
                f'{registro.parvulo.nombre} {registro.parvulo.apellido}',
                registro.parvulo.rut,
                _sala_en(registro, etiquetas_sala),
                registro.fecha.isoformat(),
                registro.get_estado_display(),
                registro.justificacion or '',
                (
                    (
                        registro.docente_responsable.get_full_name()
                        or registro.docente_responsable.username
                    )
                    if registro.docente_responsable_id
                    else ''
                ),
                _etiqueta_periodo(registro),
                registro.bloque.etiqueta if registro.bloque_id else '',
                registro.bloque.get_tipo_display() if registro.bloque_id else '',
            ]
            for registro in consultar_asistencia(filtros)
        ],
    )

    retiros = libro.create_sheet('Retiros')
    _escribir_hoja(
        retiros,
        [
            'Fecha y hora', 'Párvulo', 'RUN', 'Sala', 'Apoderado',
            'Tipo de apoderado', 'Método', 'Período',
        ],
        [
            [
                timezone.localtime(registro.fecha_hora).strftime('%d/%m/%Y %H:%M'),
                f'{registro.parvulo.nombre} {registro.parvulo.apellido}',
                registro.parvulo.rut,
                _sala_en(registro, etiquetas_sala),
                f'{registro.retirado_por.nombres} {registro.retirado_por.apellidos}',
                'Titular' if registro.retirado_por.es_titular else 'Autorizado',
                registro.get_metodo_validacion_display(),
                _etiqueta_periodo(registro),
            ]
            for registro in consultar_retiros(filtros)
        ],
    )

    observaciones = libro.create_sheet('Observaciones')
    _escribir_hoja(
        observaciones,
        [
            'Fecha', 'Hora', 'Párvulo', 'RUN', 'Sala', 'Gravedad',
            'Descripción', 'Sugerencia', 'Estado', 'Acusada por',
            'Fecha de acuse', 'Período',
        ],
        [
            [
                registro.fecha.isoformat(),
                registro.hora.strftime('%H:%M'),
                f'{registro.parvulo.nombre} {registro.parvulo.apellido}',
                registro.parvulo.rut,
                _sala_en(registro, etiquetas_sala),
                registro.get_gravedad_display(),
                registro.descripcion,
                registro.sugerencia,
                registro.get_estado_display(),
                (
                    f'{registro.acusada_por.nombres} {registro.acusada_por.apellidos}'
                    if registro.acusada_por_id
                    else ''
                ),
                (
                    registro.acusada_en.strftime('%d/%m/%Y %H:%M')
                    if registro.acusada_en
                    else ''
                ),
                _etiqueta_periodo(registro),
            ]
            for registro in consultar_observaciones(filtros)
        ],
    )

    destino = BytesIO()
    libro.save(destino)
    destino.seek(0)
    return destino
