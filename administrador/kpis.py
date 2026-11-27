"""Indicadores ejecutivos calculados desde los modelos existentes.

Todos respetan el período consultado, salvo los que se calculan con fecha real
en la propia vista del dashboard (caso de "Asistencia hoy").
"""
from django.db.models import Count, Q

from docente.models import Asistencia, InformacionImportante
from recepcion.models import Retiro


def _del_periodo(consulto, periodo):
    """Aplica el período cuando existe; sin períodos en BD no filtra."""
    if periodo is None:
        return consulto
    return consulto.filter(periodo=periodo)


def retiros_por_tipo(periodo):
    """Total de retiros del período, separados por tipo de apoderado."""
    retiros = _del_periodo(Retiro.objects.all(), periodo)
    total = retiros.count()
    titulares = retiros.filter(retirado_por__es_titular=True).count()
    autorizados = total - titulares
    return {
        'total': total,
        'titulares': titulares,
        'autorizados': autorizados,
        'porcentaje_titulares': round(titulares / total * 100) if total else 0,
    }


def asistencia_del_periodo(periodo):
    """Tasa sobre registros guardados: no se infieren días hábiles."""
    totales = _del_periodo(Asistencia.objects.all(), periodo).aggregate(
        total=Count('id'),
        presentes=Count('id', filter=Q(estado=Asistencia.EstadosAsistencia.PRESENTE)),
        ausentes=Count('id', filter=Q(estado=Asistencia.EstadosAsistencia.AUSENTE)),
        justificados=Count(
            'id', filter=Q(estado=Asistencia.EstadosAsistencia.JUSTIFICADO)
        ),
    )
    total = totales['total'] or 0
    totales['porcentaje'] = (
        round(totales['presentes'] / total * 100) if total else 0
    )
    return totales


def informacion_importante_del_periodo(periodo):
    """Cantidad de informaciones enviadas por titulares en el período."""
    return _del_periodo(InformacionImportante.objects.all(), periodo).count()
