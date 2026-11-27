"""Vistas de reportes: acceso exclusivo de administración."""
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from administrador.mixins import rol_requerido
from administrador.models import Usuario, salas_choices
from administrador.periodos import resolver_periodo, url_con_periodo
from docente.models import ObservacionPersonal, Parvulo

from .services import generar_excel, obtener_filtros, resumen_para_vista

TIPO_EXCEL = (
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def reportes_view(request):
    """Vista previa de los datos que se pueden exportar."""
    filtros = obtener_filtros(request)
    contexto = {
        'filtros': filtros,
        'periodo_seleccionado': filtros['periodo'],
        'resumen': resumen_para_vista(filtros),
        'salas': salas_choices(),
        'exportar_url': url_con_periodo(
            reverse('reportes:exportar_excel'),
            filtros['periodo'],
            desde=filtros['desde_texto'],
            hasta=filtros['hasta_texto'],
            sala=filtros['sala'],
        ),
    }
    return render(request, 'reportes/reportes.html', contexto)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def exportar_excel_view(request):
    """Descarga del reporte filtrado; nunca escribe en disco."""
    filtros = obtener_filtros(request)
    libro = generar_excel(filtros)
    periodo = filtros['periodo']
    sufijo = (
        f'{periodo.anio}_s{periodo.semestre}'
        if periodo is not None
        else 'todos'
    )
    respuesta = HttpResponse(libro.getvalue(), content_type=TIPO_EXCEL)
    respuesta['Content-Disposition'] = (
        f'attachment; filename="gesparvu_reporte_{sufijo}.xlsx"'
    )
    return respuesta


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def parvulo_imprimir_view(request, parvulo_id):
    """Ficha imprimible del párvulo con el historial del período consultado."""
    periodo = resolver_periodo(request)
    parvulo = get_object_or_404(
        Parvulo.objects.select_related('apoderado_titular'), pk=parvulo_id
    )

    novedades = parvulo.novedades.select_related('registrado_por')
    observaciones = ObservacionPersonal.objects.visibles().filter(
        parvulo=parvulo
    ).select_related('registrado_por', 'acusada_por')
    informaciones = parvulo.informaciones_importantes.select_related('registrado_por')
    if periodo is not None:
        novedades = novedades.filter(periodo=periodo)
        observaciones = observaciones.filter(periodo=periodo)
        informaciones = informaciones.filter(periodo=periodo)

    return render(
        request,
        'reportes/ficha_imprimible.html',
        {
            'parvulo': parvulo,
            'titular': parvulo.apoderado_titular,
            'novedades': novedades,
            'observaciones_personales': observaciones,
            'informaciones_importantes': informaciones,
            'periodo_seleccionado': periodo,
        },
    )
