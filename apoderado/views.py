"""Vistas del portal del apoderado: fichas, QR, autorizados, avisos y retiros."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import BooleanField, Case, F, Q, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from docente.models import InformacionImportante, Parvulo
from recepcion.models import Retiro

from .forms import (
    AutorizadoForm,
    InformacionImportanteForm,
    ParvuloApoderadoForm,
    apoderados_habilitados_para_retiro,
)
from .models import Apoderado, AvisoRetiro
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
# Portal: resumen visual con párvulos propios, autorizados y movimientos.
@login_required
def dashboard_view(request):
    """Vista principal del apoderado con accesos a fichas, QR y retiros."""
    apoderado = _obtener_apoderado(request.user)
    hijos = []
    parvulos_autorizados = []
    retiros_recientes = []
    informaciones_count = 0

    if apoderado is not None:
        hijos = list(
            apoderado.hijos_a_cargo.select_related('apoderado_titular')
            .order_by('sala_nivel', 'sala', 'apellido', 'nombre')
        )
        parvulos_autorizados = list(
            apoderado.parvulos_autorizados.select_related('apoderado_titular')
            .exclude(pk__in=[p.pk for p in hijos])
            .order_by('sala_nivel', 'sala', 'apellido', 'nombre')
        )
        retiros_recientes = list(
            Retiro.objects.filter(
                Q(retirado_por=apoderado) | Q(parvulo__apoderado_titular=apoderado)
            )
            .select_related('parvulo', 'retirado_por')
            .distinct()
            .order_by('-fecha_hora')[:5]
        )
        if apoderado.es_titular:
            informaciones_count = InformacionImportante.objects.filter(
                parvulo__apoderado_titular=apoderado
            ).count()

    context = {
        'apoderado': apoderado,
        'hijos': hijos,
        'parvulos_autorizados': parvulos_autorizados,
        'parvulos': hijos + parvulos_autorizados,
        'retiros_recientes': retiros_recientes,
        'informaciones_count': informaciones_count,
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
    """Ficha del párvulo con sus informaciones importantes y acceso a gestiones."""
    apoderado, parvulo = _parvulo_del_apoderado(request.user, parvulo_id)
    es_titular = (
        apoderado.es_titular and parvulo.apoderado_titular_id == apoderado.pk
    )

    context = {
        'apoderado': apoderado,
        'parvulo': parvulo,
        'es_titular': es_titular,
        'informaciones': parvulo.informaciones_importantes.select_related(
            'registrado_por'
        )[:10],
    }
    return render(request, 'apoderado/ficha_parvulo.html', context)


@login_required
def editar_parvulo_view(request, parvulo_id):
    """Actualiza los datos editables de la ficha desde el portal del apoderado."""
    apoderado, parvulo = _parvulo_del_apoderado(request.user, parvulo_id)

    if request.method == 'POST':
        form = ParvuloApoderadoForm(request.POST, request.FILES, instance=parvulo)
        if form.is_valid():
            form.save()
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
            informacion.save()
            messages.success(
                request,
                f'Información agregada al historial de {parvulo.nombre}. '
                'El docente podrá verla en su ficha.',
            )
            return redirect(
                'apoderado:informacion_importante_parvulo', parvulo_id=parvulo.pk
            )
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = InformacionImportanteForm()

    context = {
        'apoderado': apoderado,
        'parvulo': parvulo,
        'form': form,
        'informaciones': parvulo.informaciones_importantes.select_related(
            'registrado_por'
        ),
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
        quitar = request.POST.get('quitar', '').strip()
        if quitar.isdigit():
            autorizado = parvulo.terceros_autorizados.filter(pk=int(quitar)).first()
            if autorizado:
                parvulo.terceros_autorizados.remove(autorizado)
                messages.success(
                    request,
                    f'{autorizado.nombres} {autorizado.apellidos} ya no puede retirar a {parvulo.nombre}.',
                )
            return redirect('apoderado:autorizados_parvulo', parvulo_id=parvulo.pk)

        form = AutorizadoForm(request.POST, parvulo=parvulo)
        if form.is_valid():
            autorizado = form.cleaned_data['apoderado']
            parvulo.terceros_autorizados.add(autorizado)
            messages.success(
                request,
                f'{autorizado} ahora puede retirar a {parvulo.nombre}.',
            )
            return redirect('apoderado:autorizados_parvulo', parvulo_id=parvulo.pk)
        messages.error(request, 'Revisa el apoderado seleccionado.')
    else:
        form = AutorizadoForm(parvulo=parvulo)

    context = {
        'apoderado': apoderado,
        'parvulo': parvulo,
        'form': form,
        'autorizados': parvulo.terceros_autorizados.select_related('usuario').order_by(
            'nombres', 'apellidos'
        ),
        'disponibles': apoderados_habilitados_para_retiro(parvulo).count(),
    }
    return render(request, 'apoderado/autorizados.html', context)


# -----------------------------------------------------------------------------
# Historial de retiros: filtra por titular/autorizado y consume los avisos.
@login_required
def historial_retiros_view(request):
    """Muestra los retiros relacionados con el apoderado y su filtro de origen."""
    apoderado = _obtener_apoderado(request.user)
    if apoderado is None:
        raise PermissionDenied('Tu usuario no tiene un perfil de apoderado asociado.')

    tipo = request.GET.get('tipo', 'todos')
    if tipo not in ('todos', 'titular', 'autorizado'):
        tipo = 'todos'

    retiros = Retiro.objects.filter(
        Q(retirado_por=apoderado) | Q(parvulo__apoderado_titular=apoderado)
    ).annotate(
        retiro_del_titular=Case(
            When(retirado_por_id=F('parvulo__apoderado_titular_id'), then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        )
    ).select_related('parvulo', 'retirado_por', 'recepcionista', 'aviso').distinct()

    if tipo == 'titular':
        retiros = retiros.filter(retiro_del_titular=True)
    elif tipo == 'autorizado':
        retiros = retiros.filter(retiro_del_titular=False)

    if request.method == 'POST' and request.POST.get('marcar_leidos'):
        AvisoRetiro.objects.filter(destinatario=apoderado, leido=False).update(leido=True)
        messages.success(request, 'Avisos marcados como leídos.')
        return redirect('apoderado:historial_retiros')

    sin_leer = AvisoRetiro.objects.filter(destinatario=apoderado, leido=False).count()
    context = {
        'apoderado': apoderado,
        'retiros': retiros.order_by('-fecha_hora'),
        'tipo_seleccionado': tipo,
        'sin_leer': sin_leer,
    }
    return render(request, 'apoderado/historial_retiros.html', context)
