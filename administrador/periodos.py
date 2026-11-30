"""Utilidades de multianualidad: selección, activación y URLs por período escolar."""
from urllib.parse import urlencode

from django.db import transaction

from .models import PeriodoEscolar, Usuario, periodo_activo


SESION_PERIODO_KEY = 'periodo_escolar_id'


# -----------------------------------------------------------------------------
# Selector: la elección viaja en ?periodo= y se conserva en la sesión.
def periodos_para_selector():
    """Devuelve todos los períodos en orden cronológico para el <select>."""
    return list(PeriodoEscolar.objects.order_by('anio', 'semestre'))


def puede_elegir_periodo(usuario):
    """Solo administración (o superusuario) puede consultar otros períodos."""
    return bool(
        getattr(usuario, 'is_authenticated', False)
        and (
            getattr(usuario, 'is_superuser', False)
            or getattr(usuario, 'rol', None) == Usuario.Roles.ADMINISTRADOR
        )
    )


def resolver_periodo(request):
    """Resuelve el período a consultar: GET, sesión y, por último, el activo.

    Recepcionistas, docentes y apoderados trabajan siempre en el período
    activo: no pueden cambiarlo por GET, POST ni sesión.
    """
    sesion = getattr(request, 'session', {})
    usuario = getattr(request, 'user', None)
    if not puede_elegir_periodo(usuario):
        sesion.pop(SESION_PERIODO_KEY, None)
        return periodo_activo()

    solicitado = request.GET.get('periodo') or request.POST.get('periodo')

    if solicitado:
        if str(solicitado).isdigit():
            periodo = PeriodoEscolar.objects.filter(pk=int(solicitado)).first()
            if periodo is not None:
                sesion[SESION_PERIODO_KEY] = periodo.pk
                return periodo
        sesion.pop(SESION_PERIODO_KEY, None)
        return periodo_activo()

    guardado = sesion.get(SESION_PERIODO_KEY)
    if guardado:
        periodo = PeriodoEscolar.objects.filter(pk=guardado).first()
        if periodo is not None:
            return periodo
        sesion.pop(SESION_PERIODO_KEY, None)

    return periodo_activo()


def activar_periodo(periodo):
    """Deja un solo período activo; los nuevos registros usarán este."""
    with transaction.atomic():
        PeriodoEscolar.objects.filter(activo=True).exclude(pk=periodo.pk).update(
            activo=False
        )
        periodo.activo = True
        periodo.save(update_fields=['activo'])
    return periodo


def url_con_periodo(url, periodo=None, **params):
    """Agrega el período y otros filtros a una URL, sin duplicar parámetros."""
    consulta = {
        clave: str(valor)
        for clave, valor in params.items()
        if valor not in (None, '')
    }
    if periodo is not None:
        consulta['periodo'] = str(periodo.pk)
    if not consulta:
        return url
    separador = '&' if '?' in url else '?'
    return f'{url}{separador}{urlencode(consulta)}'
