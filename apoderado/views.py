"""Vistas del portal del apoderado: fichas, QR, autorizados, avisos y retiros."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import BooleanField, Case, F, Q, Value, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from administrador.models import (
    EventoAuditoria,
    Usuario,
    periodo_activo as obtener_periodo_activo,
    salas_choices,
)
from administrador.periodos import resolver_periodo, url_con_periodo
from docente.models import InformacionImportante, ObservacionPersonal, Parvulo
from recepcion.models import Retiro

from .forms import (
    AutorizadoForm,
    InformacionImportanteForm,
    ParvuloApoderadoForm,
    apoderados_habilitados_para_retiro,
)
from .models import Apoderado, AutorizacionRetiro, AvisoRetiro, NotificacionApoderado
from .notificaciones_service import (
    notificar_alta_autorizado,
    notificar_ficha_actualizada,
    notificar_revocacion_autorizado,
)
from .services import generar_imagen_qr_base64, regenerar_token_qr


# -----------------------------------------------------------------------------
# Acceso: el perfil de apoderado define qué párvulos puede consultar.
def _obtener_apoderado(user):
    """Devuelve el perfil de apoderado asociado al usuario autenticado."""
    return Apoderado.objects.filter(usuario=user).first()


def _exigir_perfil(user):
    """Verifica que el usuario tenga un perfil de apoderado asociado."""
    apoderado = _obtener_apoderado(user)
    if apoderado is None:
        raise PermissionDenied('Tu usuario no tiene un perfil de apoderado asociado.')
    return apoderado


def _parvulo_del_apoderado(user, parvulo_id):
    """Devuelve el apoderado y un párvulo vinculado, o 404 si no lo está."""
    apoderado = _obtener_apoderado(user)
    if apoderado is None:
        raise PermissionDenied('Tu usuario no tiene un perfil de apoderado asociado.')

    parvulo = get_object_or_404(
        Parvulo.objects.filter(
            Q(apoderado_titular=apoderado) | Q(terceros_autorizados=apoderado)
        ).distinct(),
        pk=parvulo_id,
    )
    return apoderado, parvulo


def _exigir_titular(apoderado, parvulo):
    """Verifica que el apoderado sea el titular del párvulo."""
    if not apoderado.es_titular or parvulo.apoderado_titular_id != apoderado.pk:
        raise PermissionDenied('Esta acción es exclusiva del apoderado titular.')


# -----------------------------------------------------------------------------
# Filtros: fechas del historial de retiros (GET o POST, según el formulario).
def _fecha_de(valor):
    """Convierte YYYY-MM-DD a date; devuelve None si está vacío o es inválido."""
    texto = (valor or '').strip()
    if not texto:
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


# -----------------------------------------------------------------------------
# Portal: resumen visual con párvulos propios, autorizados y movimientos.
@login_required
def dashboard_view(request):
    """Vista principal del apoderado con accesos a fichas, QR y retiros."""
    periodo = resolver_periodo(request)
    apoderado = _obtener_apoderado(request.user)
    hijos = []
    parvulos_autorizados = []
    retiros_recientes = []
    informaciones_count = 0

    if apoderado is not None:
        hijos = list(
            apoderado.hijos_a_cargo.filter(activo=True)
            .select_related('apoderado_titular')
            .order_by('sala_nivel', 'sala', 'apellido', 'nombre')
        )
        ids_vigentes = AutorizacionRetiro.objects.vigentes().filter(
            apoderado=apoderado
        ).values_list('parvulo_id', flat=True)
        parvulos_autorizados = list(
            Parvulo.objects.filter(activo=True, pk__in=ids_vigentes)
            .select_related('apoderado_titular')
            .exclude(pk__in=[p.pk for p in hijos])
            .order_by('sala_nivel', 'sala', 'apellido', 'nombre')
        )
        consulta_retiros = Retiro.objects.filter(
            Q(retirado_por=apoderado) | Q(parvulo__apoderado_titular=apoderado)
        )
        if periodo is not None:
            consulta_retiros = consulta_retiros.filter(periodo=periodo)
        retiros_recientes = list(
            consulta_retiros.select_related('parvulo', 'retirado_por')
            .distinct()
            .order_by('-fecha_hora')[:5]
        )
        if apoderado.es_titular:
            consulta_informaciones = InformacionImportante.objects.filter(
                parvulo__apoderado_titular=apoderado
            )
            if periodo is not None:
                consulta_informaciones = consulta_informaciones.filter(periodo=periodo)
            informaciones_count = consulta_informaciones.count()

    context = {
        'apoderado': apoderado,
        'hijos': hijos,
        'parvulos_autorizados': parvulos_autorizados,
        'parvulos': hijos + parvulos_autorizados,
        'retiros_recientes': retiros_recientes,
        'informaciones_count': informaciones_count,
        'periodo_seleccionado': periodo,
        'qr_vigente': bool(
            apoderado
            and apoderado.token_qr_actual
            and apoderado.token_qr_expira
            and apoderado.token_qr_expira > timezone.now()
        ),
    }
    return render(request, 'apoderado/dashboard.html', context)


@login_required
def generar_qr_view(request):
    """Genera (o regenera) el código QR del apoderado y lo muestra en pantalla."""
    apoderado = _obtener_apoderado(request.user)
    if apoderado is None:
        messages.error(request, 'Tu usuario no tiene un perfil de apoderado asociado.')
        return redirect('apoderado:dashboard')

    if not apoderado.foto:
        messages.error(
            request,
            'Para generar tu código QR necesitas una foto de perfil. '
            'Contacta a administración para registrar tu foto.',
        )
        return redirect('apoderado:dashboard')

    token = regenerar_token_qr(apoderado)
    qr_base64 = generar_imagen_qr_base64(token)

    context = {
        'apoderado': apoderado,
        'qr_base64': qr_base64,
        'token': token,
        'expira': apoderado.token_qr_expira,
    }
    return render(request, 'apoderado/generar_qr.html', context)


@login_required
def ficha_parvulo_view(request, parvulo_id):
    """Ficha del párvulo con informaciones filtradas por período escolar."""
    periodo = resolver_periodo(request)
    apoderado, parvulo = _parvulo_del_apoderado(request.user, parvulo_id)
    es_titular = (
        apoderado.es_titular and parvulo.apoderado_titular_id == apoderado.pk
    )

    informaciones = parvulo.informaciones_importantes.select_related('registrado_por')
    anotaciones = ObservacionPersonal.objects.visibles().filter(
        parvulo=parvulo
    ).select_related('registrado_por')
    if periodo is not None:
        informaciones = informaciones.filter(periodo=periodo)
        anotaciones = anotaciones.filter(periodo=periodo)

    context = {
        'apoderado': apoderado,
        'parvulo': parvulo,
        'es_titular': es_titular,
        'informaciones': informaciones[:10],
        'anotaciones': anotaciones[:10],
        'periodo_seleccionado': periodo,
    }
    return render(request, 'apoderado/ficha_parvulo.html', context)


@login_required
@require_POST
@transaction.atomic
def acusar_observacion_view(request, observacion_id):
    """El titular acusa recibo de una anotación del docente."""
    observacion = get_object_or_404(ObservacionPersonal, pk=observacion_id)
    apoderado, parvulo = _parvulo_del_apoderado(request.user, observacion.parvulo_id)
    _exigir_titular(apoderado, parvulo)

    if observacion.estado == ObservacionPersonal.Estados.PENDIENTE:
        observacion.estado = ObservacionPersonal.Estados.ACUSADA
        observacion.acusada_por = apoderado
        observacion.acusada_en = timezone.now()
        observacion.save(update_fields=['estado', 'acusada_por', 'acusada_en'])
        EventoAuditoria.objects.create(
            usuario=request.user,
            accion=EventoAuditoria.Acciones.ACUSAR_ANOTACION,
            parvulo=parvulo,
            detalle=f'Anotación {observacion.pk} acusada por {apoderado.rut}',
            periodo=observacion.periodo,
        )
        messages.success(request, 'Acuse de recibo registrado.')
    else:
        messages.error(request, 'Esta anotación ya estaba acusada o no está disponible.')

    return redirect(url_con_periodo(
        reverse('apoderado:ficha_parvulo', args=[parvulo.pk]),
        resolver_periodo(request),
    ))


@login_required
def editar_parvulo_view(request, parvulo_id):
    """Actualiza los datos editables de la ficha desde el portal del apoderado."""
    apoderado, parvulo = _parvulo_del_apoderado(request.user, parvulo_id)

    if request.method == 'POST':
        form = ParvuloApoderadoForm(request.POST, request.FILES, instance=parvulo)
        if form.is_valid():
            hubo_cambios = bool(
                set(form.changed_data) & set(ParvuloApoderadoForm.Meta.fields)
            )
            form.save()
            if hubo_cambios:
                notificar_ficha_actualizada(parvulo, apoderado, actor=request.user)
            messages.success(
                request,
                f'Ficha de {parvulo.nombre} {parvulo.apellido} actualizada correctamente.',
            )
            return redirect('apoderado:ficha_parvulo', parvulo_id=parvulo.pk)
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = ParvuloApoderadoForm(instance=parvulo)

    context = {
        'apoderado': apoderado,
        'parvulo': parvulo,
        'form': form,
    }
    return render(request, 'apoderado/parvulo_form.html', context)


# -----------------------------------------------------------------------------
# Información importante: solo el titular puede agregar antecedentes.
@login_required
def informacion_importante_view(request, parvulo_id=None):
    """Registra y muestra información importante enviada por el titular."""
    periodo = resolver_periodo(request)
    apoderado = _exigir_perfil(request.user)
    if not apoderado.es_titular:
        raise PermissionDenied('Esta acción es exclusiva del apoderado titular.')

    if parvulo_id is None:
        hijos = apoderado.hijos_a_cargo.order_by('sala_nivel', 'sala', 'apellido', 'nombre')
        return render(
            request,
            'apoderado/seleccionar_parvulo.html',
            {
                'apoderado': apoderado,
                'parvulos': hijos,
                'titulo': 'Información importante',
                'url_destino': 'apoderado:informacion_importante_parvulo',
                'descripcion': (
                    'Elige un párvulo para enviar un antecedente al docente.'
                ),
            },
        )

    parvulo = get_object_or_404(apoderado.hijos_a_cargo, pk=parvulo_id)
    _exigir_titular(apoderado, parvulo)

    if request.method == 'POST':
        form = InformacionImportanteForm(request.POST)
        if form.is_valid():
            informacion = form.save(commit=False)
            informacion.parvulo = parvulo
            informacion.registrado_por = apoderado
            informacion.periodo = obtener_periodo_activo()
            informacion.save()
            messages.success(
                request,
                f'Información agregada al historial de {parvulo.nombre}. '
                'El docente podrá verla en su ficha.',
            )
            destino = reverse(
                'apoderado:informacion_importante_parvulo', args=[parvulo.pk]
            )
            return redirect(url_con_periodo(destino, periodo))
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = InformacionImportanteForm()

    informaciones = parvulo.informaciones_importantes.select_related('registrado_por')
    if periodo is not None:
        informaciones = informaciones.filter(periodo=periodo)

    context = {
        'apoderado': apoderado,
        'parvulo': parvulo,
        'form': form,
        'informaciones': informaciones,
        'periodo_seleccionado': periodo,
    }
    return render(request, 'apoderado/informacion_importante.html', context)


# -----------------------------------------------------------------------------
# Autorizados: el titular asigna usuarios ya registrados para retiro.
@login_required
def autorizados_view(request, parvulo_id=None):
    """Gestiona los terceros autorizados para retirar al párvulo."""
    apoderado = _exigir_perfil(request.user)
    if not apoderado.es_titular:
        raise PermissionDenied('Esta acción es exclusiva del apoderado titular.')

    if parvulo_id is None:
        hijos = apoderado.hijos_a_cargo.order_by('sala_nivel', 'sala', 'apellido', 'nombre')
        return render(
            request,
            'apoderado/seleccionar_parvulo.html',
            {
                'apoderado': apoderado,
                'parvulos': hijos,
                'titulo': 'Autorizados para retiro',
                'url_destino': 'apoderado:autorizados_parvulo',
                'descripcion': (
                    'Elige un párvulo para asignar quién puede retirarlo.'
                ),
            },
        )

    parvulo = get_object_or_404(apoderado.hijos_a_cargo, pk=parvulo_id)
    _exigir_titular(apoderado, parvulo)

    if request.method == 'POST':
        accion = request.POST.get('quitar') or request.POST.get('revocar')
        if accion and accion.isdigit():
            autorizacion = AutorizacionRetiro.objects.filter(
                parvulo=parvulo, apoderado_id=int(accion)
            ).first()
            if autorizacion is not None and not autorizacion.revocada:
                autorizacion.revocada = True
                autorizacion.fecha_revocacion = timezone.now()
                autorizacion.motivo_revocacion = 'Revocada por el apoderado titular'
                autorizacion.save(update_fields=[
                    'revocada', 'fecha_revocacion', 'motivo_revocacion'
                ])
                EventoAuditoria.objects.create(
                    usuario=request.user,
                    accion=EventoAuditoria.Acciones.BAJA_AUTORIZADO,
                    parvulo=parvulo,
                    detalle=f'Autorizado {autorizacion.apoderado.rut} revocado por el titular',
                )
                notificar_revocacion_autorizado(
                    parvulo,
                    parvulo.apoderado_titular,
                    autorizacion.apoderado,
                    actor=request.user,
                )
                messages.success(
                    request,
                    f'{autorizacion.apoderado.nombres} {autorizacion.apoderado.apellidos} '
                    f'ya no puede retirar a {parvulo.nombre}.',
                )
            return redirect('apoderado:autorizados_parvulo', parvulo_id=parvulo.pk)

        form = AutorizadoForm(request.POST, parvulo=parvulo)
        if form.is_valid():
            autorizado = form.cleaned_data['apoderado']
            fecha = form.cleaned_data['fecha_vigencia']
            autorizacion, creada = AutorizacionRetiro.objects.get_or_create(
                parvulo=parvulo,
                apoderado=autorizado,
                defaults={'fecha_vigencia': fecha, 'creada_por': request.user},
            )
            if not creada:
                autorizacion.fecha_vigencia = fecha
                autorizacion.revocada = False
                autorizacion.fecha_revocacion = None
                autorizacion.motivo_revocacion = ''
                autorizacion.save(update_fields=[
                    'fecha_vigencia', 'revocada', 'fecha_revocacion', 'motivo_revocacion'
                ])
            EventoAuditoria.objects.create(
                usuario=request.user,
                accion=EventoAuditoria.Acciones.ALTA_AUTORIZADO,
                parvulo=parvulo,
                detalle=f'Autorizado {autorizado.rut} con vigencia hasta {fecha.isoformat()}',
            )
            notificar_alta_autorizado(
                parvulo, parvulo.apoderado_titular, autorizado, fecha, actor=request.user
            )
            messages.success(
                request,
                f'{autorizado} puede retirar a {parvulo.nombre} hasta el {fecha:%d/%m/%Y}.',
            )
            return redirect('apoderado:autorizados_parvulo', parvulo_id=parvulo.pk)
        messages.error(request, 'Revisa el apoderado y la fecha de vigencia.')
    else:
        form = AutorizadoForm(parvulo=parvulo)

    context = {
        'apoderado': apoderado,
        'parvulo': parvulo,
        'form': form,
        'autorizados': AutorizacionRetiro.objects.filter(parvulo=parvulo)
        .select_related('apoderado', 'apoderado__usuario')
        .order_by('apoderado__nombres', 'apoderado__apellidos'),
        'disponibles': apoderados_habilitados_para_retiro(parvulo).count(),
    }
    return render(request, 'apoderado/autorizados.html', context)


# -----------------------------------------------------------------------------
# Historial de retiros: filtra por período, origen, sala, párvulo y fechas.
@login_required
def historial_retiros_view(request):
    """Muestra los retiros del apoderado con todos sus filtros disponibles."""
    periodo = resolver_periodo(request)
    apoderado = _obtener_apoderado(request.user)
    if apoderado is None:
        raise PermissionDenied('Tu usuario no tiene un perfil de apoderado asociado.')

    tipo = request.GET.get('tipo') or request.POST.get('tipo') or 'todos'
    if tipo not in ('todos', 'titular', 'autorizado'):
        tipo = 'todos'
    desde_texto = request.GET.get('desde') or request.POST.get('desde') or ''
    hasta_texto = request.GET.get('hasta') or request.POST.get('hasta') or ''
    sala = request.GET.get('sala') or request.POST.get('sala') or ''
    parvulo_texto = request.GET.get('parvulo') or request.POST.get('parvulo') or ''
    desde = _fecha_de(desde_texto)
    hasta = _fecha_de(hasta_texto)

    parvulos = Parvulo.objects.filter(
        Q(apoderado_titular=apoderado) | Q(terceros_autorizados=apoderado)
    ).distinct().order_by('sala_nivel', 'sala', 'apellido', 'nombre')
    salas_disponibles = salas_choices()

    retiros = Retiro.objects.filter(
        Q(retirado_por=apoderado) | Q(parvulo__apoderado_titular=apoderado)
    ).annotate(
        retiro_del_titular=Case(
            When(retirado_por_id=F('parvulo__apoderado_titular_id'), then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        )
    ).select_related('parvulo', 'retirado_por', 'recepcionista', 'aviso').distinct()

    if periodo is not None:
        retiros = retiros.filter(periodo=periodo)
    if tipo == 'titular':
        retiros = retiros.filter(retiro_del_titular=True)
    elif tipo == 'autorizado':
        retiros = retiros.filter(retiro_del_titular=False)
    if desde:
        retiros = retiros.filter(fecha_hora__date__gte=desde)
    if hasta:
        retiros = retiros.filter(fecha_hora__date__lte=hasta)
    if sala:
        retiros = retiros.filter(
            Q(sala=sala) | Q(sala='', parvulo__sala=sala)
        )
    if parvulo_texto.isdigit():
        retiros = retiros.filter(parvulo_id=int(parvulo_texto))

    if request.method == 'POST' and request.POST.get('marcar_leidos'):
        NotificacionApoderado.objects.filter(
            destinatario=apoderado,
            tipo=NotificacionApoderado.Tipos.RETIRO_REGISTRADO,
            leido=False,
        ).update(leido=True, leido_en=timezone.now())
        messages.success(request, 'Avisos de retiro marcados como leídos.')
        return redirect(url_con_periodo(
            reverse('apoderado:historial_retiros'),
            periodo,
            tipo=tipo,
            desde=desde_texto,
            hasta=hasta_texto,
            sala=sala,
            parvulo=parvulo_texto,
        ))

    sin_leer = NotificacionApoderado.objects.filter(
        destinatario=apoderado,
        tipo=NotificacionApoderado.Tipos.RETIRO_REGISTRADO,
        leido=False,
    ).count()
    context = {
        'apoderado': apoderado,
        'retiros': retiros.order_by('-fecha_hora'),
        'parvulos': parvulos,
        'salas_disponibles': salas_disponibles,
        'tipo_seleccionado': tipo,
        'sala_seleccionada': sala,
        'parvulo_seleccionado': parvulo_texto,
        'sin_leer': sin_leer,
        'periodo_seleccionado': periodo,
        'desde': desde_texto,
        'hasta': hasta_texto,
    }
    return render(request, 'apoderado/historial_retiros.html', context)


# -----------------------------------------------------------------------------
# Bandeja in-app: historial de todos los cambios internos del apoderado.
@login_required
def notificaciones_view(request):
    """Lista las notificaciones propias con filtros y paginación."""
    apoderado = _exigir_perfil(request.user)
    consulta = NotificacionApoderado.objects.filter(destinatario=apoderado)

    tipo = request.GET.get('tipo') or request.POST.get('tipo') or ''
    if tipo not in dict(NotificacionApoderado.Tipos.choices):
        tipo = ''
    estado = request.GET.get('estado') or request.POST.get('estado') or ''
    if estado not in ('leidas', 'sin_leer'):
        estado = ''
    if tipo:
        consulta = consulta.filter(tipo=tipo)
    if estado == 'leidas':
        consulta = consulta.filter(leido=True)
    elif estado == 'sin_leer':
        consulta = consulta.filter(leido=False)

    if request.method == 'POST' and request.POST.get('marcar_todos'):
        consulta.filter(leido=False).update(leido=True, leido_en=timezone.now())
        messages.success(request, 'Notificaciones marcadas como leídas.')
        return redirect(url_con_periodo(
            reverse('apoderado:notificaciones'),
            resolver_periodo(request),
            tipo=tipo,
            estado=estado,
        ))

    pagina = Paginator(consulta.select_related('parvulo', 'retiro'), 50).get_page(
        request.GET.get('page')
    )
    return render(request, 'apoderado/notificaciones.html', {
        'apoderado': apoderado,
        'notificaciones': pagina,
        'tipos': NotificacionApoderado.Tipos.choices,
        'tipo_seleccionado': tipo,
        'estado_seleccionado': estado,
        'sin_leer': NotificacionApoderado.objects.filter(
            destinatario=apoderado, leido=False
        ).count(),
    })


# -----------------------------------------------------------------------------
# Avisos in-app: el apoderado consulta las novedades para mostrar toasts.
@login_required
@require_GET
def avisos_nuevos_view(request):
    """Devuelve JSON con notificaciones sin leer; no las marca como leídas."""
    apoderado = _obtener_apoderado(request.user)
    if apoderado is None:
        raise PermissionDenied('Tu usuario no tiene un perfil de apoderado asociado.')

    avisos = (
        NotificacionApoderado.objects.filter(destinatario=apoderado, leido=False)
        .select_related('parvulo')
        .order_by('-creado')[:5]
    )
    datos = []
    for aviso in avisos:
        datos.append({
            'id': aviso.pk,
            'titulo': aviso.titulo,
            'mensaje': aviso.mensaje,
            'fecha': aviso.creado.isoformat(),
            'tipo': aviso.tipo,
            'url': aviso.url or reverse('apoderado:notificaciones'),
        })
    return JsonResponse({'avisos': datos})


# -----------------------------------------------------------------------------
# Avisos in-app: marcar individualmente solo las notificaciones propias.
@login_required
@require_POST
def marcar_aviso_leido_view(request, aviso_id):
    """Marca como leída una notificación cuyo destinatario es el apoderado actual."""
    apoderado = _obtener_apoderado(request.user)
    if apoderado is None:
        raise PermissionDenied('Tu usuario no tiene un perfil de apoderado asociado.')

    aviso = get_object_or_404(
        NotificacionApoderado, pk=aviso_id, destinatario=apoderado
    )
    aviso.leido = True
    aviso.leido_en = timezone.now()
    aviso.save(update_fields=['leido', 'leido_en'])
    messages.success(request, 'Notificación marcada como leída.')

    destino = request.POST.get('next') or reverse('apoderado:notificaciones')
    if not url_has_allowed_host_and_scheme(
        destino,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        destino = reverse('apoderado:notificaciones')
    return redirect(destino)
