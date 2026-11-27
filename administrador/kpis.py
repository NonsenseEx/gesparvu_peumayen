"""Indicadores ejecutivos calculados desde los modelos existentes.

Todos respetan el período consultado, salvo los que se calculan con fecha real
en la propia vista del dashboard (caso de "Asistencia hoy").
"""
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
    """Tasa sobre párvulos únicos: varios bloques no inflan el indicador."""
    estados_por_parvulo = {}
    registros = _del_periodo(Asistencia.objects.all(), periodo).values_list(
        'parvulo_id', 'estado'
    )
    for parvulo_id, estado in registros:
        estados_por_parvulo.setdefault(parvulo_id, set()).add(estado)

    presente = Asistencia.EstadosAsistencia.PRESENTE
    justificado = Asistencia.EstadosAsistencia.JUSTIFICADO
    presentes = sum(presente in estados for estados in estados_por_parvulo.values())
    justificados = sum(
        presente not in estados and justificado in estados
        for estados in estados_por_parvulo.values()
    )
    total = len(estados_por_parvulo)
    return {
        'total': total,
        'presentes': presentes,
        'ausentes': total - presentes - justificados,
        'justificados': justificados,
        'porcentaje': round(presentes / total * 100) if total else 0,
    }


def informacion_importante_del_periodo(periodo):
    """Cantidad de informaciones enviadas por titulares en el período."""
    return _del_periodo(InformacionImportante.objects.all(), periodo).count()
