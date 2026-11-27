"""Vistas del módulo docente: chat, mi sala, perfil, fichas y observaciones."""
from datetime import date, time
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from administrador.mixins import rol_requerido
from administrador.models import (
    EventoAuditoria,
    Usuario,
    periodo_activo as obtener_periodo_activo,
)
from administrador.periodos import resolver_periodo, url_con_periodo

from .forms import ObservacionPersonalForm, PerfilDocenteForm
from .models import (
    Asistencia,
    LoteAsistencia,
    Novedad,
    ObservacionPersonal,
    Parvulo,
)


# -----------------------------------------------------------------------------
# Utilidades de acceso: el docente puede elegir libremente entre las 10 salas.
def _es_admin(user):
    """Indica si el usuario tiene acceso global."""
    return user.is_superuser or user.rol == Usuario.Roles.ADMINISTRADOR


def _niveles_visibles():
    """Devuelve los niveles disponibles en orden."""
    return Parvulo.Niveles.choices


def _salas_cards(fecha=None):
    """Devuelve las 10 salas ordenadas con su nivel y URL de acceso."""
    niveles = dict(Parvulo.Niveles.choices)
    base = reverse('docente:mi_sala')
    tarjetas = []
    for valor, etiqueta in Usuario.Salas.choices:
        nivel = Usuario.Salas.nivel_de(valor)
        parametros = {'nivel': nivel, 'sala': valor}
        if fecha is not None:
            parametros['fecha'] = fecha
        consulta = urlencode(parametros)
        tarjetas.append({
            'numero': valor,
            'nombre': etiqueta.split(' · ')[0],
            'nivel': nivel,
            'etiqueta_nivel': niveles.get(nivel, ''),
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


def _url_con_filtros(nivel, sala, periodo=None, fecha=None):
    """Construye la URL de retorno conservando sala, período y fecha elegida."""
    return url_con_periodo(
        reverse('docente:mi_sala'), periodo, nivel=nivel, sala=sala, fecha=fecha
    )


def _fecha_elegida(request):
    """Lee la fecha del marcaje: solo hoy o una fecha válida del período activo."""
    hoy = timezone.localdate()
    texto = (request.GET.get('fecha') or request.POST.get('fecha') or '').strip()
    if not texto:
        return hoy, False
    try:
        fecha = date.fromisoformat(texto)
    except ValueError:
        return hoy, True
    activo = obtener_periodo_activo()
    fuera_de_rango = (
        fecha > hoy
        or activo is not None
        and not (activo.fecha_inicio <= fecha <= activo.fecha_fin)
    )
    return (hoy, True) if fuera_de_rango else (fecha, False)


def _hora_serializada(hora):
    """Convierte una hora a texto para guardarla en el snapshot JSON."""
    return hora.isoformat() if hora else None


def _hora_desde(texto):
    """Convierte una hora serializada de vuelta en objeto time."""
    return time.fromisoformat(texto) if texto else None


def _registrar_evento(request, accion, parvulo=None, detalle='', periodo=None):
    """Escribe un evento de auditoría asociado a la petición actual."""
    return EventoAuditoria.objects.create(
        usuario=request.user,
        accion=accion,
        parvulo=parvulo,
        detalle=detalle,
        ip=request.META.get('REMOTE_ADDR') or None,
        periodo=periodo or obtener_periodo_activo(),
    )


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
def dashboard_view(request):
    """Compatibilidad: el panel anterior redirige a 'Mi sala de clases'."""
    return redirect('docente:mi_sala')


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
    """Selector de las 10 salas con marcaje masivo por sala/fecha y deshacer."""
    periodo = resolver_periodo(request)
    nivel, sala = _filtro_de_sala(request)
    fecha, fecha_invalida = _fecha_elegida(request)
    activo = obtener_periodo_activo()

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
            cambios = []
            for parvulo in parvulos:
                anterior = Asistencia.objects.filter(
                    parvulo=parvulo, fecha=fecha, periodo=activo
                ).first()
                marca_presente = str(parvulo.pk) in presentes
                estado = (
                    Asistencia.EstadosAsistencia.PRESENTE
                    if marca_presente
                    else Asistencia.EstadosAsistencia.AUSENTE
                )
                estado_actual_nuevo = parvulo.estado_actual
                if parvulo.estado_actual != Parvulo.Estados.RETIRADO:
                    estado_actual_nuevo = (
                        Parvulo.Estados.PRESENTE
                        if marca_presente
                        else Parvulo.Estados.AUSENTE
                    )
                cambios.append({
                    'parvulo_id': parvulo.pk,
                    'existia': anterior is not None,
                    'estado_anterior': anterior.estado if anterior else None,
                    'estado_nuevo': estado,
                    'hora_ingreso_anterior': _hora_serializada(
                        anterior.hora_ingreso if anterior else None
                    ),
                    'hora_ingreso_nuevo': _hora_serializada(
                        timezone.localtime().time() if marca_presente else None
                    ),
                    'justificacion_anterior': anterior.justificacion if anterior else '',
                    'docente_anterior_id': (
                        anterior.docente_responsable_id if anterior else None
                    ),
                    'estado_actual_anterior': parvulo.estado_actual,
                    'estado_actual_nuevo': estado_actual_nuevo,
                })

            for parvulo, cambio in zip(parvulos, cambios):
                Asistencia.objects.update_or_create(
                    parvulo=parvulo,
                    fecha=fecha,
                    defaults={
                        'hora_ingreso': cambio['hora_ingreso_nuevo'],
                        'estado': cambio['estado_nuevo'],
                        'docente_responsable': request.user,
                        # Las altas siempre van al período activo, no al consultado.
                        'periodo': activo,
                    },
                )
                if cambio['estado_actual_nuevo'] != parvulo.estado_actual:
                    parvulo.estado_actual = cambio['estado_actual_nuevo']
                    parvulo.save(update_fields=['estado_actual'])

            lote = LoteAsistencia.objects.create(
                fecha=fecha,
                sala=sala,
                periodo=activo,
                creado_por=request.user,
                cambios=cambios,
            )
            _registrar_evento(
                request,
                EventoAuditoria.Acciones.ASISTENCIA_MASIVA,
                detalle=(
                    f'Lote {lote.pk} · sala {sala} · {fecha.isoformat()} · '
                    f'{len(parvulos)} párvulo(s)'
                ),
                periodo=activo,
            )

        if fecha_invalida:
            messages.error(
                request,
                'La fecha no es válida o está fuera del período activo; '
                'se registró con la fecha de hoy.',
            )
        messages.success(
            request,
            f'Asistencia de {len(parvulos)} párvulo(s) registrada para el '
            f'{fecha.strftime("%d/%m/%Y")}.',
        )
        return redirect(_url_con_filtros(nivel, sala, periodo, fecha.isoformat()))

    consulta_estados = Asistencia.objects.filter(fecha=fecha)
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

    lotes = (
        LoteAsistencia.objects.filter(periodo=activo).select_related('creado_por')[:5]
        if activo is not None
        else []
    )
    niveles = dict(_niveles_visibles())
    salas = dict(Usuario.Salas.choices)
    tarjetas = _salas_cards(fecha.isoformat())
    if nivel:
        tarjetas = [tarjeta for tarjeta in tarjetas if tarjeta['nivel'] == nivel]
    context = {
        'filas': filas,
        'niveles': _niveles_visibles(),
        'salas': tarjetas,
        'nivel_seleccionado': nivel,
        'sala_seleccionada': sala,
        'sala_etiqueta': salas.get(sala, ''),
        'sala_nivel': niveles.get(nivel, ''),
        'total_parvulos': len(parvulos),
        'fecha': fecha,
        'fecha_invalida': fecha_invalida,
        'lotes_recientes': lotes,
        'es_admin': _es_admin(request.user),
        'periodo_seleccionado': periodo,
    }
    return render(request, 'docente/mi_sala.html', context)


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
@require_POST
@transaction.atomic
def deshacer_asistencia_view(request, lote_id):
    """Restaura el estado previo de un marcaje masivo del período activo."""
    lote = get_object_or_404(LoteAsistencia, pk=lote_id)
    if not _es_admin(request.user) and lote.creado_por_id != request.user.pk:
        raise PermissionDenied('Solo puedes deshacer tus propios marcajes.')

    periodo = resolver_periodo(request)
    activo = obtener_periodo_activo()
    destino = _url_con_filtros(
        request.POST.get('nivel') or '',
        lote.sala,
        periodo,
        lote.fecha.isoformat(),
    )

    if lote.deshecho or activo is None or lote.periodo_id != activo.pk:
        messages.error(request, 'Ese marcaje ya fue deshecho o no es del período activo.')
        return redirect(destino)

    for cambio in lote.cambios:
        parvulo_id = cambio['parvulo_id']
        if cambio['existia']:
            Asistencia.objects.update_or_create(
                parvulo_id=parvulo_id,
                fecha=lote.fecha,
                defaults={
                    'estado': (
                        cambio['estado_anterior']
                        or Asistencia.EstadosAsistencia.AUSENTE
                    ),
                    'hora_ingreso': _hora_desde(cambio['hora_ingreso_anterior']),
                    'justificacion': cambio['justificacion_anterior'] or '',
                    'docente_responsable_id': cambio['docente_anterior_id'],
                    'periodo': lote.periodo,
                },
            )
        else:
            Asistencia.objects.filter(
                parvulo_id=parvulo_id,
                fecha=lote.fecha,
                periodo=lote.periodo,
                estado=cambio['estado_nuevo'],
            ).delete()
        Parvulo.objects.filter(
            pk=parvulo_id, estado_actual=cambio['estado_actual_nuevo']
        ).update(estado_actual=cambio['estado_actual_anterior'])

    lote.deshecho = True
    lote.deshecho_por = request.user
    lote.deshecho_en = timezone.now()
    lote.save(update_fields=['deshecho', 'deshecho_por', 'deshecho_en'])
    _registrar_evento(
        request,
        EventoAuditoria.Acciones.DESHACER_ASISTENCIA,
        detalle=f'Lote {lote.pk} · sala {lote.sala} · {lote.fecha.isoformat()}',
        periodo=lote.periodo,
    )
    messages.success(request, 'El marcaje masivo fue deshecho correctamente.')
    return redirect(destino)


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
    observaciones = ObservacionPersonal.objects.visibles().filter(
        parvulo=parvulo
    ).select_related('registrado_por', 'acusada_por')
    observaciones_retiradas = ObservacionPersonal.objects.filter(
        parvulo=parvulo, estado=ObservacionPersonal.Estados.RETIRADA
    ).select_related('registrado_por', 'retirada_por')
    informaciones = parvulo.informaciones_importantes.select_related('registrado_por')
    if periodo is not None:
        novedades = novedades.filter(periodo=periodo)
        observaciones = observaciones.filter(periodo=periodo)
        observaciones_retiradas = observaciones_retiradas.filter(periodo=periodo)
        informaciones = informaciones.filter(periodo=periodo)

    context = {
        'parvulo': parvulo,
        'titular': parvulo.apoderado_titular,
        'terceros': parvulo.terceros_autorizados.all(),
        'novedades': novedades[:10],
        'observaciones_personales': observaciones[:20],
        'observaciones_retiradas': observaciones_retiradas[:20],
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


def _destino_de_anotacion(request, parvulo_id):
    """Vuelve a la ficha conservando el período, nivel y sala consultados."""
    return redirect(url_con_periodo(
        reverse('docente:ficha_parvulo', args=[parvulo_id]),
        resolver_periodo(request),
        nivel=request.POST.get('nivel'),
        sala=request.POST.get('sala'),
    ))


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
@require_POST
@transaction.atomic
def retirar_observacion_view(request, observacion_id):
    """Quita una anotación de la ficha, conservándola para auditoría."""
    observacion = get_object_or_404(ObservacionPersonal, pk=observacion_id)
    motivo = (request.POST.get('motivo') or '').strip()

    if observacion.estado == ObservacionPersonal.Estados.RETIRADA:
        messages.error(request, 'La anotación ya estaba retirada de la ficha.')
    elif not motivo:
        messages.error(request, 'Debes indicar el motivo del retiro.')
    else:
        observacion.estado = ObservacionPersonal.Estados.RETIRADA
        observacion.retirada_por = request.user
        observacion.retirada_en = timezone.now()
        observacion.motivo_retiro = motivo
        observacion.save(update_fields=[
            'estado', 'retirada_por', 'retirada_en', 'motivo_retiro'
        ])
        _registrar_evento(
            request,
            EventoAuditoria.Acciones.RETIRAR_ANOTACION,
            parvulo=observacion.parvulo,
            detalle=f'Anotación {observacion.pk} · motivo: {motivo}',
            periodo=observacion.periodo,
        )
        messages.success(request, 'La anotación fue retirada de la ficha.')

    return _destino_de_anotacion(request, observacion.parvulo_id)


@rol_requerido(Usuario.Roles.DOCENTE, Usuario.Roles.ADMINISTRADOR)
@require_POST
@transaction.atomic
def restaurar_observacion_view(request, observacion_id):
    """Devuelve una anotación retirada a la ficha del párvulo."""
    observacion = get_object_or_404(ObservacionPersonal, pk=observacion_id)

    if observacion.estado != ObservacionPersonal.Estados.RETIRADA:
        messages.error(request, 'La anotación no estaba retirada de la ficha.')
    else:
        motivo_previos = observacion.motivo_retiro
        observacion.estado = ObservacionPersonal.Estados.PENDIENTE
        observacion.retirada_por = None
        observacion.retirada_en = None
        observacion.motivo_retiro = ''
        observacion.save(update_fields=[
            'estado', 'retirada_por', 'retirada_en', 'motivo_retiro'
        ])
        _registrar_evento(
            request,
            EventoAuditoria.Acciones.RESTAURAR_ANOTACION,
            parvulo=observacion.parvulo,
            detalle=f'Anotación {observacion.pk} · motivo previo: {motivo_previos}',
            periodo=observacion.periodo,
        )
        messages.success(request, 'La anotación volvió a la ficha.')

    return _destino_de_anotacion(request, observacion.parvulo_id)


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
