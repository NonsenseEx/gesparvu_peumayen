"""Vistas del módulo docente: chat, mi sala, perfil, fichas y observaciones."""
from urllib.parse import urlencode

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from administrador.mixins import rol_requerido
from administrador.models import Usuario, periodo_activo as obtener_periodo_activo
from administrador.periodos import resolver_periodo, url_con_periodo

from .forms import ObservacionPersonalForm, PerfilDocenteForm
from .models import Asistencia, Novedad, ObservacionPersonal, Parvulo


# -----------------------------------------------------------------------------
# Utilidades de acceso: el docente puede elegir libremente entre las 10 salas.
def _es_admin(user):
    """Indica si el usuario tiene acceso global."""
    return user.is_superuser or user.rol == Usuario.Roles.ADMINISTRADOR


def _niveles_visibles():
    """Devuelve los niveles disponibles en orden."""
    return Parvulo.Niveles.choices


def _salas_cards():
    """Devuelve las 10 salas ordenadas con su nivel y URL de acceso."""
    niveles = dict(Parvulo.Niveles.choices)
    base = reverse('docente:mi_sala')
    tarjetas = []
    for valor, etiqueta in Usuario.Salas.choices:
        nivel = Usuario.Salas.nivel_de(valor)
        consulta = urlencode({'nivel': nivel, 'sala': valor})
        tarjetas.append({
            'numero': valor,
            'nombre': etiqueta.split(' · ')[0],
            'nivel': niveles.get(nivel, ''),
            'url': f'{base}?{consulta}',
        })
    return tarjetas


def _filtro_de_sala(request):
    """Lee y valida la sala elegida; el nivel se deriva de la sala."""
    niveles = dict(_niveles_visibles())
    salas = dict(Usuario.Salas.choices)

    sala = (request.GET.get('sala') or request.POST.get('sala') or '').strip()
    if sala not in salas:
        sala = ''

    nivel_solicitado = (
        request.GET.get('nivel') or request.POST.get('nivel') or ''
    ).strip()
    if sala:
        nivel = Usuario.Salas.nivel_de(sala) or ''
    elif nivel_solicitado in niveles:
        nivel = nivel_solicitado
    else:
        nivel = ''
    return nivel, sala


def _parvulos_visibles(user):
    """Devuelve los párvulos que el docente/administrador puede gestionar."""
    return Parvulo.objects.all()


def _url_con_filtros(nivel, sala, periodo=None):
    """Construye la URL de retorno conservando sala y período activos."""
    return url_con_periodo(
        reverse('docente:mi_sala'), periodo, nivel=nivel, sala=sala
    )


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
def dashboard_view(request):
    """Compatibilidad: el panel anterior redirige a 'Mi sala de clases'."""
    return redirect('docente:mi_sala')


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
def chat_view(request):
    """Chat de emergencia entre docentes, recepción y administración."""
    return render(request, 'docente/chat.html')


@rol_requerido(Usuario.Roles.DOCENTE)
def perfil_view(request):
    """Permite al docente actualizar sus datos personales y contraseña."""
    if request.method == 'POST':
        form = PerfilDocenteForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Tus datos personales se actualizaron correctamente.')
            return redirect('docente:perfil')
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = PerfilDocenteForm(instance=request.user)

    return render(request, 'docente/perfil.html', {'form': form})


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
def mi_sala_view(request):
    """Selector de las 10 salas con listado de párvulos y marcaje de asistencia."""
    periodo = resolver_periodo(request)
    nivel, sala = _filtro_de_sala(request)

    parvulos = []
    if sala:
        parvulos = list(
            _parvulos_visibles(request.user)
            .filter(sala=sala, sala_nivel=nivel)
            .select_related('apoderado_titular')
            .order_by('apellido', 'nombre')
        )

    if request.method == 'POST' and sala and parvulos:
        presentes = set(request.POST.getlist('presentes'))
        ids_validos = {str(parvulo.pk) for parvulo in parvulos}
        presentes &= ids_validos

        with transaction.atomic():
            for parvulo in parvulos:
                marca_presente = str(parvulo.pk) in presentes
                estado = (
                    Asistencia.EstadosAsistencia.PRESENTE
                    if marca_presente
                    else Asistencia.EstadosAsistencia.AUSENTE
                )
                Asistencia.objects.update_or_create(
                    parvulo=parvulo,
                    fecha=timezone.localdate(),
                    defaults={
                        'hora_ingreso': (
                            timezone.localtime().time() if marca_presente else None
                        ),
                        'estado': estado,
                        'docente_responsable': request.user,
                        # Las altas siempre van al período activo, no al consultado.
                        'periodo': obtener_periodo_activo(),
                    },
                )
                if parvulo.estado_actual != Parvulo.Estados.RETIRADO:
                    parvulo.estado_actual = (
                        Parvulo.Estados.PRESENTE
                        if marca_presente
                        else Parvulo.Estados.AUSENTE
                    )
                    parvulo.save(update_fields=['estado_actual'])

        messages.success(
            request,
            f'Asistencia de {len(parvulos)} párvulo(s) registrada para la fecha de hoy.',
        )
        return redirect(_url_con_filtros(nivel, sala, periodo))

    consulta_estados = Asistencia.objects.filter(fecha=timezone.localdate())
    if periodo is not None:
        consulta_estados = consulta_estados.filter(periodo=periodo)
    estados = dict(consulta_estados.values_list('parvulo_id', 'estado'))
    filas = [
        {
            'parvulo': parvulo,
            'presente': (
                estados.get(parvulo.pk) == Asistencia.EstadosAsistencia.PRESENTE
            ),
            'estado': estados.get(parvulo.pk),
        }
        for parvulo in parvulos
    ]

    niveles = dict(_niveles_visibles())
    salas = dict(Usuario.Salas.choices)
    context = {
        'filas': filas,
        'niveles': _niveles_visibles(),
        'salas': _salas_cards(),
        'nivel_seleccionado': nivel,
        'sala_seleccionada': sala,
        'sala_etiqueta': salas.get(sala, ''),
        'sala_nivel': niveles.get(nivel, ''),
        'total_parvulos': len(parvulos),
        'fecha': timezone.localdate(),
        'periodo_seleccionado': periodo,
    }
    return render(request, 'docente/mi_sala.html', context)


# Compatibilidad con enlaces y tests que usaban el nombre anterior.
asistencia_sala_view = mi_sala_view


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
def ficha_parvulo_view(request, parvulo_id):
    """Ficha personal, de salud y con historial filtrado por período."""
    periodo = resolver_periodo(request)
    parvulo = get_object_or_404(
        Parvulo.objects.select_related('apoderado_titular').prefetch_related(
            'terceros_autorizados'
        ),
        pk=parvulo_id,
    )

    novedades = parvulo.novedades.select_related('registrado_por')
    observaciones = parvulo.observaciones_personales.select_related('registrado_por')
    informaciones = parvulo.informaciones_importantes.select_related('registrado_por')
    if periodo is not None:
        novedades = novedades.filter(periodo=periodo)
        observaciones = observaciones.filter(periodo=periodo)
        informaciones = informaciones.filter(periodo=periodo)

    context = {
        'parvulo': parvulo,
        'titular': parvulo.apoderado_titular,
        'terceros': parvulo.terceros_autorizados.all(),
        'novedades': novedades[:10],
        'observaciones_personales': observaciones[:20],
        'informaciones_importantes': informaciones[:20],
        'puede_editar': _es_admin(request.user),
        'puede_registrar_observacion': True,
        'periodo_seleccionado': periodo,
    }
    return render(request, 'parvulos/ficha_parvulo.html', context)


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
def registrar_observacion_view(request, parvulo_id):
    """Agrega una observación personal al historial del párvulo."""
    periodo = resolver_periodo(request)
    parvulo = get_object_or_404(_parvulos_visibles(request.user), pk=parvulo_id)

    if request.method == 'POST':
        form = ObservacionPersonalForm(request.POST)
        if form.is_valid():
            observacion = form.save(commit=False)
            observacion.parvulo = parvulo
            observacion.registrado_por = request.user
            observacion.periodo = obtener_periodo_activo()
            observacion.save()
            messages.success(
                request,
                f'Observación agregada al historial de {parvulo.nombre}.',
            )
            destino = reverse('docente:ficha_parvulo', args=[parvulo.pk])
            return redirect(url_con_periodo(
                destino,
                periodo,
                nivel=request.GET.get('nivel'),
                sala=request.GET.get('sala'),
            ))
        messages.error(request, 'Revisa los datos de la observación.')
    else:
        form = ObservacionPersonalForm()

    return render(
        request,
        'docente/observacion_form.html',
        {'form': form, 'parvulo': parvulo},
    )


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
def registrar_actividad_view(request):
    """Formulario para guardar novedades de alimentación, sueño, conducta o salud."""
    periodo = resolver_periodo(request)
    if request.method == 'POST':
        parvulo_id = request.POST.get('parvulo') or ''
        categoria = request.POST.get('categoria')
        observaciones = (request.POST.get('observaciones') or '').strip()

        destino_actividad = url_con_periodo(
            reverse('docente:registrar_actividad'), periodo
        )
        if not parvulo_id.isdigit() or categoria not in Novedad.Categorias.values:
            messages.error(request, 'Selecciona un párvulo y una categoría válidos.')
            return redirect(destino_actividad)
        if not observaciones:
            messages.error(request, 'Debes escribir el detalle de la novedad.')
            return redirect(destino_actividad)

        parvulo = get_object_or_404(
            _parvulos_visibles(request.user), pk=int(parvulo_id)
        )
        Novedad.objects.create(
            parvulo=parvulo,
            categoria=categoria,
            observaciones=observaciones,
            registrado_por=request.user,
            periodo=obtener_periodo_activo(),
        )
        messages.success(request, f'Novedad registrada para {parvulo.nombre}.')
        return redirect(url_con_periodo(reverse('docente:mi_sala'), periodo))

    return render(
        request,
        'docente/registrar_actividad.html',
        {
            'parvulos': _parvulos_visibles(request.user).order_by('apellido', 'nombre'),
            'categorias': Novedad.Categorias.choices,
        },
    )
