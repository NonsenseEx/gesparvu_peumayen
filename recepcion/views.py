"""Vistas de recepción: asistencia, validación de QR y registro de retiros."""
import base64
import binascii
import hashlib
import json
from datetime import time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from administrador.mixins import rol_requerido
from administrador.models import Usuario
from administrador.validators import formatear_rut
from apoderado.models import Apoderado, AvisoRetiro
from docente.models import Asistencia, Parvulo

from .models import Retiro


# -----------------------------------------------------------------------------
# Utilidades: movimientos del día y conversión de la firma dibujada en el navegador.
def _movimientos_de_hoy():
    """Consolida ingresos y retiros de hoy para el resumen de recepción."""
    movimientos = []

    ingresos = Asistencia.objects.filter(
        fecha=timezone.localdate()
    ).select_related('parvulo').order_by('-hora_ingreso')[:10]
    for asistencia in ingresos:
        movimientos.append({
            'tipo': 'ENTRADA',
            'hora': asistencia.hora_ingreso,
            'parvulo': asistencia.parvulo,
            'adulto_responsable': None,
        })

    retiros = Retiro.objects.filter(
        fecha_hora__date=timezone.localdate()
    ).select_related('parvulo', 'retirado_por').order_by('-fecha_hora')[:10]
    for retiro in retiros:
        movimientos.append({
            'tipo': 'SALIDA',
            'hora': retiro.fecha_hora.time(),
            'parvulo': retiro.parvulo,
            'adulto_responsable': (
                f'{retiro.retirado_por.nombres} {retiro.retirado_por.apellidos}'
            ),
        })

    movimientos.sort(key=lambda mov: mov['hora'] or time.min, reverse=True)
    return movimientos[:10]


def _firma_desde_data_url(data_url):
    """Decodifica una firma PNG en base64 (canvas) y devuelve sus bytes."""
    if not data_url or ',' not in data_url or not data_url.startswith('data:image/'):
        return None
    try:
        contenido = base64.b64decode(data_url.split(',', 1)[1], validate=True)
    except (ValueError, binascii.Error):
        return None
    return contenido or None


@login_required
def dashboard_view(request):
    """Panel general de portería y recepción."""
    context = {
        'ultimos_movimientos': _movimientos_de_hoy(),
    }
    return render(request, 'recepcion/dashboard.html', context)


@login_required
def registro_asistencia_view(request):
    """Marcaje de ingreso por RUT y listado de la jornada actual."""
    if request.method == 'POST':
        rut = formatear_rut(request.POST.get('rut'))
        parvulo = Parvulo.objects.filter(rut=rut).first()
        if parvulo is None:
            messages.error(request, 'Párvulo o RUT no encontrado.')
            return redirect('recepcion:registro_asistencia')

        docente = Usuario.objects.filter(
            rol=Usuario.Roles.DOCENTE,
            sala_nivel=parvulo.sala_nivel,
            is_active=True,
        ).first()
        Asistencia.objects.update_or_create(
            parvulo=parvulo,
            fecha=timezone.localdate(),
            defaults={
                'hora_ingreso': timezone.localtime().time(),
                'estado': Asistencia.EstadosAsistencia.PRESENTE,
                'docente_responsable': docente,
            },
        )
        if parvulo.estado_actual != Parvulo.Estados.RETIRADO:
            parvulo.estado_actual = Parvulo.Estados.PRESENTE
            parvulo.save(update_fields=['estado_actual'])

        messages.success(
            request,
            f'Asistencia registrada para {parvulo.nombre} {parvulo.apellido}.',
        )
        return redirect('recepcion:registro_asistencia')

    asistencias_hoy = Asistencia.objects.filter(
        fecha=timezone.localdate()
    ).select_related('parvulo', 'docente_responsable').order_by('-hora_ingreso')

    context = {
        'asistencias_hoy': asistencias_hoy,
    }
    return render(request, 'recepcion/registro_asistencia.html', context)


@rol_requerido(Usuario.Roles.RECEPCION, Usuario.Roles.ADMINISTRADOR)
@require_POST
def validar_qr_view(request):
    """Valida el token de un QR escaneado y devuelve el apoderado y sus párvulos."""
    token = None
    if request.content_type == 'application/json':
        try:
            datos = json.loads(request.body)
            token = datos.get('token') if isinstance(datos, dict) else None
        except (TypeError, ValueError):
            token = None
    else:
        token = request.POST.get('token')

    token = (token or '').strip()
    if not token:
        return JsonResponse(
            {'valido': False, 'error': 'No se recibió ningún código QR.'},
            status=400,
        )

    apoderado = Apoderado.objects.filter(token_qr_actual=token).first()
    if apoderado is None:
        return JsonResponse(
            {'valido': False, 'error': 'El código QR no corresponde a un apoderado registrado.'},
            status=404,
        )

    if not apoderado.token_qr_expira or apoderado.token_qr_expira < timezone.now():
        return JsonResponse(
            {'valido': False, 'error': 'El código QR está vencido. Solicita uno nuevo al apoderado.'},
            status=410,
        )

    if not apoderado.foto:
        return JsonResponse(
            {
                'valido': False,
                'error': 'El apoderado no tiene foto de perfil registrada. '
                         'No es posible validar el retiro.',
            },
            status=409,
        )

    parvulos = list(apoderado.hijos_a_cargo.all()) + list(apoderado.parvulos_autorizados.all())
    parvulos_unicos = {p.id: p for p in parvulos}

    def _url_imagen(imagen):
        if not imagen:
            return None
        try:
            return request.build_absolute_uri(imagen.url)
        except ValueError:
            return None

    return JsonResponse({
        'valido': True,
        'token': token,
        'apoderado': {
            'nombre': f'{apoderado.nombres} {apoderado.apellidos}',
            'rut': apoderado.rut,
            'tipo': 'Titular' if apoderado.es_titular else 'Tercero Autorizado',
            'foto_url': _url_imagen(apoderado.foto),
        },
        'parvulos': [
            {
                'id': p.id,
                'nombre': f'{p.nombre} {p.apellido}',
                'rut': p.rut,
                'nivel': p.get_sala_nivel_display(),
                'estado': p.get_estado_actual_display(),
                'foto_url': _url_imagen(p.foto),
            }
            for p in parvulos_unicos.values()
        ],
        'expira': apoderado.token_qr_expira.strftime('%d/%m/%Y %H:%M'),
    })


# -----------------------------------------------------------------------------
# Retiro: se registró la identidad del apoderado; ahora se guarda la salida.
@rol_requerido(Usuario.Roles.RECEPCION, Usuario.Roles.ADMINISTRADOR)
@require_POST
@transaction.atomic
def confirmar_retiro_view(request):
    """Registra un retiro con firma digital e invalida el QR utilizado."""
    token = (request.POST.get('token') or '').strip()
    parvulo_id = request.POST.get('parvulo') or ''
    apoderado = Apoderado.objects.select_for_update().filter(
        token_qr_actual=token
    ).first()

    if (
        apoderado is None
        or not apoderado.token_qr_expira
        or apoderado.token_qr_expira < timezone.now()
    ):
        return JsonResponse(
            {'valido': False, 'error': 'El QR ya no es vigente. Solicita uno nuevo.'},
            status=410,
        )

    if not parvulo_id.isdigit():
        return JsonResponse(
            {'valido': False, 'error': 'Selecciona un párvulo válido.'},
            status=400,
        )

    parvulo_id = int(parvulo_id)
    autorizados = {
        p.id for p in apoderado.hijos_a_cargo.all()
    } | {
        p.id for p in apoderado.parvulos_autorizados.all()
    }
    if parvulo_id not in autorizados:
        return JsonResponse(
            {'valido': False, 'error': 'El párvulo no está autorizado con este QR.'},
            status=403,
        )

    contenido_firma = _firma_desde_data_url(request.POST.get('firma'))
    if contenido_firma is None:
        return JsonResponse(
            {'valido': False, 'error': 'La firma digital es obligatoria.'},
            status=400,
        )

    parvulo = Parvulo.objects.select_related('apoderado_titular').get(pk=parvulo_id)
    retiro = Retiro.objects.create(
        parvulo=parvulo,
        retirado_por=apoderado,
        recepcionista=request.user,
        metodo_validacion=Retiro.Metodos.QR,
        firma_digital=ContentFile(contenido_firma, name='firma.png'),
        hash_firma=hashlib.sha256(contenido_firma).hexdigest(),
    )

    # Aviso interno para el titular: queda sin leer si retira un autorizado.
    AvisoRetiro.objects.get_or_create(
        retiro=retiro,
        defaults={
            'destinatario': parvulo.apoderado_titular,
            'leido': parvulo.apoderado_titular_id == apoderado.pk,
        },
    )

    parvulo.estado_actual = Parvulo.Estados.RETIRADO
    parvulo.save(update_fields=['estado_actual'])

    # El QR es de un solo uso: se elimina apenas se concreta el retiro.
    apoderado.token_qr_actual = None
    apoderado.token_qr_expira = None
    apoderado.save(update_fields=['token_qr_actual', 'token_qr_expira'])

    return JsonResponse({
        'valido': True,
        'mensaje': f'Retiro registrado para {parvulo.nombre}.',
    })
