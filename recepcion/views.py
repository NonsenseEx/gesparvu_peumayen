"""Vistas de recepción: asistencia, validación de QR y registro de retiros."""
import base64
import binascii
import hashlib
import json
from datetime import time
from io import BytesIO

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from PIL import Image, UnidentifiedImageError

from administrador.mixins import rol_requerido
from administrador.models import (
    EventoAuditoria,
    Usuario,
    periodo_activo as obtener_periodo_activo,
    salas_choices,
)
from administrador.periodos import resolver_periodo, url_con_periodo
from administrador.services.emergencias import estado_bloqueo
from administrador.validators import formatear_rut
from apoderado.models import Apoderado, AutorizacionRetiro, AvisoRetiro
from apoderado.notificaciones_service import notificar_retiro
from docente.bloques import bloque_para_hora, nota_fuera_de_horario
from docente.models import Asistencia, Parvulo

from .models import Retiro


# -----------------------------------------------------------------------------
# Utilidades: movimientos del día y conversión de la firma dibujada en el navegador.
def _movimientos_de_hoy(periodo=None):
    """Consolida ingresos y retiros de hoy, separados por período escolar."""
    movimientos = []

    consulta_ingresos = Asistencia.objects.filter(fecha=timezone.localdate())
    consulta_retiros = Retiro.objects.filter(fecha_hora__date=timezone.localdate())
    if periodo is not None:
        consulta_ingresos = consulta_ingresos.filter(periodo=periodo)
        consulta_retiros = consulta_retiros.filter(periodo=periodo)

    ingresos = consulta_ingresos.select_related('parvulo', 'bloque').order_by(
        '-hora_ingreso'
    )
    vistos = set()
    for asistencia in ingresos:
        # Un párvulo puede tener varios bloques en el día: se muestra una
        # sola entrada, la más reciente.
        if asistencia.parvulo_id in vistos:
            continue
        vistos.add(asistencia.parvulo_id)
        movimientos.append({
            'tipo': 'ENTRADA',
            'hora': asistencia.hora_ingreso,
            'parvulo': asistencia.parvulo,
            'adulto_responsable': None,
        })
        if len(movimientos) >= 10:
            break

    retiros = consulta_retiros.select_related('parvulo', 'retirado_por').order_by(
        '-fecha_hora'
    )[:10]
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
    """Decodifica y valida la firma del canvas; devuelve (bytes, error)."""
    if not data_url or ',' not in data_url or not data_url.startswith('data:image/'):
        return None, 'Formato de firma no válido.'
    cabecera, _, payload = data_url.partition(',')
    mime = cabecera[5:].split(';', 1)[0].lower()
    if mime not in settings.FIRMA_MIME_PERMITIDOS:
        return None, 'Formato de imagen no permitido. Usa PNG o JPEG.'
    try:
        contenido = base64.b64decode(payload, validate=True)
    except (ValueError, binascii.Error):
        return None, 'La firma no es una imagen válida.'
    if not contenido:
        return None, 'La firma está vacía.'
    if len(contenido) > settings.FIRMA_MAX_BYTES:
        return None, 'La firma es demasiado grande.'
    ancho_max, alto_max = settings.FIRMA_DIMENSION_MAX
    try:
        with Image.open(BytesIO(contenido)) as imagen:
            imagen.verify()
        with Image.open(BytesIO(contenido)) as imagen:
            if imagen.width > ancho_max or imagen.height > alto_max:
                return None, 'Las dimensiones de la firma son demasiado grandes.'
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        return None, 'La firma no es una imagen válida.'
    return contenido, None


def _ip_de_la_peticion(request):
    """Obtiene la IP del cliente para la bitácora de auditoría."""
    cabecera = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if cabecera:
        return cabecera.split(',', 1)[0].strip()
    return request.META.get('REMOTE_ADDR') or None


def _registrar_evento(request, accion, parvulo=None, detalle=''):
    """Escribe un evento de auditoría asociado a la petición actual."""
    return EventoAuditoria.objects.create(
        usuario=request.user,
        accion=accion,
        parvulo=parvulo,
        detalle=detalle,
        ip=_ip_de_la_peticion(request),
    )


@login_required
def dashboard_view(request):
    """Panel general de portería y recepción filtrado por período."""
    periodo = resolver_periodo(request)
    context = {
        'ultimos_movimientos': _movimientos_de_hoy(periodo),
        'periodo_seleccionado': periodo,
    }
    return render(request, 'recepcion/dashboard.html', context)


@login_required
def registro_asistencia_view(request):
    """Marcaje de ingreso por RUT y listado de la jornada actual."""
    periodo = resolver_periodo(request)
    if request.method == 'POST':
        estado_asistencia = estado_bloqueo()
        if estado_asistencia['bloqueado']:
            messages.error(
                request,
                'El marcaje de asistencia está bloqueado en este momento. '
                'Contacta a administración si necesitas registrar un ingreso.',
            )
            return redirect(url_con_periodo(
                reverse('recepcion:registro_asistencia'), periodo
            ))
        rut = formatear_rut(request.POST.get('rut'))
        parvulo = Parvulo.objects.filter(rut=rut, activo=True).first()
        if parvulo is None:
            messages.error(request, 'Párvulo no encontrado o ya egresado.')
            return redirect(url_con_periodo(
                reverse('recepcion:registro_asistencia'), periodo
            ))

        docente = Usuario.objects.filter(
            rol=Usuario.Roles.DOCENTE,
            sala_nivel=parvulo.sala_nivel,
            is_active=True,
        ).first()
        hora_registro = timezone.localtime().time()
        bloque, fuera_de_horario = bloque_para_hora(hora_registro)
        valores = {
            'hora_ingreso': hora_registro,
            'estado': Asistencia.EstadosAsistencia.PRESENTE,
            'docente_responsable': docente,
            # Las altas siempre van al período activo, no al consultado.
            'periodo': obtener_periodo_activo(),
            'bloque': bloque,
            'sala': parvulo.sala_id or '',
        }
        if fuera_de_horario:
            valores['justificacion'] = nota_fuera_de_horario(
                hora_registro, bloque
            )
        Asistencia.objects.update_or_create(
            parvulo=parvulo,
            fecha=timezone.localdate(),
            bloque=bloque,
            defaults=valores,
        )
        if parvulo.estado_actual != Parvulo.Estados.RETIRADO:
            parvulo.estado_actual = Parvulo.Estados.PRESENTE
            parvulo.save(update_fields=['estado_actual'])

        messages.success(
            request,
            f'Asistencia registrada para {parvulo.nombre} {parvulo.apellido}.',
        )
        return redirect(url_con_periodo(
            reverse('recepcion:registro_asistencia'), periodo
        ))

    consulta_asistencias = Asistencia.objects.filter(fecha=timezone.localdate())
    if periodo is not None:
        consulta_asistencias = consulta_asistencias.filter(periodo=periodo)
    asistencias_hoy = consulta_asistencias.select_related(
        'parvulo', 'docente_responsable', 'bloque'
    ).order_by('-hora_ingreso')

    context = {
        'asistencias_hoy': asistencias_hoy,
        'periodo_seleccionado': periodo,
        'estado_bloqueo': estado_bloqueo(),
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
        _registrar_evento(request, EventoAuditoria.Acciones.QR_RECHAZADO, detalle='Token vacío')
        return JsonResponse(
            {'valido': False, 'error': 'No se recibió ningún código QR.'},
            status=400,
        )

    apoderado = Apoderado.objects.filter(token_qr_actual=token).first()
    if apoderado is None:
        _registrar_evento(
            request, EventoAuditoria.Acciones.QR_RECHAZADO,
            detalle='Token no corresponde a un apoderado',
        )
        return JsonResponse(
            {'valido': False, 'error': 'El código QR no corresponde a un apoderado registrado.'},
            status=404,
        )

    if not apoderado.token_qr_expira or apoderado.token_qr_expira < timezone.now():
        _registrar_evento(
            request, EventoAuditoria.Acciones.QR_RECHAZADO,
            detalle=f'QR vencido del apoderado {apoderado.rut}',
        )
        return JsonResponse(
            {'valido': False, 'error': 'El código QR está vencido. Solicita uno nuevo al apoderado.'},
            status=410,
        )

    if not apoderado.foto:
        _registrar_evento(
            request, EventoAuditoria.Acciones.QR_RECHAZADO,
            detalle=f'Apoderado {apoderado.rut} sin foto de perfil',
        )
        return JsonResponse(
            {
                'valido': False,
                'error': 'El apoderado no tiene foto de perfil registrada. '
                         'No es posible validar el retiro.',
            },
            status=409,
        )

    # Solo autorizaciones vigentes: revocadas y vencidas dejan de aparecer.
    ids_autorizados = AutorizacionRetiro.objects.vigentes().filter(
        apoderado=apoderado
    ).values_list('parvulo_id', flat=True)
    parvulos = list(apoderado.hijos_a_cargo.filter(activo=True)) + list(
        Parvulo.objects.filter(activo=True, pk__in=ids_autorizados)
    )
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
# Lista de retiros del día y comprobante imprimible (no es una cola de solicitudes).
@rol_requerido(Usuario.Roles.RECEPCION, Usuario.Roles.ADMINISTRADOR)
def lista_retiros_view(request):
    """Lista los retiros ya registrados hoy, separados por período y sala."""
    periodo = resolver_periodo(request)
    sala = (request.GET.get('sala') or '').strip()
    if sala not in dict(salas_choices()):
        sala = ''

    hoy = timezone.localdate()
    consulta = Retiro.objects.filter(fecha_hora__date=hoy)
    if periodo is not None:
        consulta = consulta.filter(periodo=periodo)
    if sala:
        consulta = consulta.filter(
            Q(sala=sala) | Q(sala='', parvulo__sala=sala)
        )

    retiros = consulta.select_related(
        'parvulo', 'retirado_por', 'recepcionista', 'periodo'
    ).order_by('-fecha_hora')
    filas = [
        {
            'retiro': retiro,
            'firma_valida': retiro.verificar_integridad_firma(),
        }
        for retiro in retiros
    ]
    total = consulta.count()
    titulares = consulta.filter(retirado_por__es_titular=True).count()
    rechazos_qr = EventoAuditoria.objects.filter(
        accion=EventoAuditoria.Acciones.QR_RECHAZADO,
        fecha_hora__date=hoy,
    ).count()

    return render(request, 'recepcion/lista_retiros.html', {
        'retiros': filas,
        'total': total,
        'titulares': titulares,
        'autorizados': total - titulares,
        'rechazos_qr': rechazos_qr,
        'salas': salas_choices(),
        'sala_seleccionada': sala,
        'periodo_seleccionado': periodo,
    })


@rol_requerido(Usuario.Roles.RECEPCION, Usuario.Roles.ADMINISTRADOR)
def comprobante_retiro_view(request, retiro_id):
    """Comprobante imprimible de un retiro ya confirmado."""
    retiro = get_object_or_404(
        Retiro.objects.select_related(
            'parvulo', 'retirado_por', 'recepcionista', 'periodo'
        ),
        pk=retiro_id,
    )
    return render(request, 'recepcion/comprobante_retiro.html', {
        'retiro': retiro,
        'firma_valida': retiro.verificar_integridad_firma(),
        'periodo_seleccionado': resolver_periodo(request),
    })


# -----------------------------------------------------------------------------
# Retiro: se registró la identidad del apoderado; ahora se guarda la salida.
@rol_requerido(Usuario.Roles.RECEPCION, Usuario.Roles.ADMINISTRADOR)
@require_POST
@transaction.atomic
def confirmar_retiro_view(request):
    """Registra un retiro con firma digital y consume el QR de forma atómica."""
    token = (request.POST.get('token') or '').strip()
    parvulo_id = request.POST.get('parvulo') or ''
    apoderado = Apoderado.objects.filter(token_qr_actual=token).first()

    if (
        apoderado is None
        or not apoderado.token_qr_expira
        or apoderado.token_qr_expira < timezone.now()
    ):
        _registrar_evento(
            request, EventoAuditoria.Acciones.QR_RECHAZADO,
            detalle='Intento de retiro con QR inexistente o vencido',
        )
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
        p.id for p in apoderado.hijos_a_cargo.filter(activo=True)
    } | set(
        AutorizacionRetiro.objects.vigentes().filter(
            apoderado=apoderado, parvulo__activo=True
        ).values_list('parvulo_id', flat=True)
    )
    if parvulo_id not in autorizados:
        autorizacion = AutorizacionRetiro.objects.filter(
            parvulo_id=parvulo_id, apoderado=apoderado
        ).first()
        if autorizacion is None:
            motivo = 'sin autorización registrada'
        elif autorizacion.revocada:
            motivo = 'autorización revocada'
        elif (
            autorizacion.fecha_vigencia
            and autorizacion.fecha_vigencia < timezone.localdate()
        ):
            motivo = 'autorización vencida'
        else:
            motivo = 'párvulo no activo'
        _registrar_evento(
            request, EventoAuditoria.Acciones.QR_RECHAZADO,
            detalle=f'Párvulo {parvulo_id} no autorizado para {apoderado.rut}: {motivo}',
        )
        return JsonResponse(
            {
                'valido': False,
                'error': f'El párvulo no está autorizado con este QR ({motivo}).',
            },
            status=403,
        )

    contenido_firma, error_firma = _firma_desde_data_url(request.POST.get('firma'))
    if error_firma:
        return JsonResponse(
            {'valido': False, 'error': error_firma},
            status=400,
        )

    parvulo = Parvulo.objects.select_related('apoderado_titular').get(pk=parvulo_id)

    # Consumo condicional: en SQLite select_for_update() no bloquea, por lo que
    # este UPDATE atómico es la garantía real de que el QR se use una sola vez.
    consumidos = Apoderado.objects.filter(
        pk=apoderado.pk, token_qr_actual=token
    ).update(token_qr_actual=None, token_qr_expira=None)
    if consumidos != 1:
        _registrar_evento(
            request, EventoAuditoria.Acciones.QR_RECHAZADO,
            parvulo=parvulo, detalle='QR ya consumido (doble uso evitado)',
        )
        return JsonResponse(
            {'valido': False, 'error': 'El QR ya fue utilizado. Solicita uno nuevo.'},
            status=410,
        )

    retiro = Retiro.objects.create(
        parvulo=parvulo,
        retirado_por=apoderado,
        recepcionista=request.user,
        metodo_validacion=Retiro.Metodos.QR,
        firma_digital=ContentFile(contenido_firma, name='firma.png'),
        hash_firma=hashlib.sha256(contenido_firma).hexdigest(),
        # El retiro siempre pertenece al período activo, aunque se esté
        # consultando otro período en la interfaz.
        periodo=obtener_periodo_activo(),
        sala=parvulo.sala_id or '',
    )
    _registrar_evento(
        request,
        EventoAuditoria.Acciones.RETIRAR_QR,
        parvulo=parvulo,
        detalle=f'Retiro {retiro.pk} · apoderado {apoderado.rut} · hash {retiro.hash_firma}',
    )

    # Aviso interno para el titular: queda sin leer si retira un autorizado.
    AvisoRetiro.objects.get_or_create(
        retiro=retiro,
        defaults={
            'destinatario': parvulo.apoderado_titular,
            'leido': parvulo.apoderado_titular_id == apoderado.pk,
            'periodo': retiro.periodo,
        },
    )
    notificar_retiro(retiro, parvulo.apoderado_titular, sufijo='titular')
    if apoderado.pk != parvulo.apoderado_titular_id and apoderado.usuario_id:
        notificar_retiro(retiro, apoderado, sufijo='retirador')

    parvulo.estado_actual = Parvulo.Estados.RETIRADO
    parvulo.save(update_fields=['estado_actual'])

    return JsonResponse({
        'valido': True,
        'mensaje': f'Retiro registrado para {parvulo.nombre}.',
    })
