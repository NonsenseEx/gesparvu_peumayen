"""Vistas del panel de emergencia del administrador."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from administrador.forms_emergencia import (
    BloqueoAsistenciaForm,
    ComunicadoEmergenciaForm,
    ContactoEmergenciaDirectorioForm,
    ContactoParvuloEmergenciaForm,
    DeclararEmergenciaForm,
    FinalizarEmergenciaForm,
)
from administrador.mixins import rol_requerido
from administrador.models import (
    BloqueoAsistencia,
    ComunicacionEmergencia,
    ContactoEmergenciaDirectorio,
    EmergenciaPISE,
    EventoAuditoria,
    Usuario,
    salas_choices,
)
from administrador.periodos import resolver_periodo, url_con_periodo
from administrador.services.emergencias import (
    aforo_presente,
    bloquear_asistencia_dia,
    contactos_para_comunicado,
    crear_comunicado,
    declarar_emergencia,
    desbloquear_asistencia_dia,
    emergencia_activa,
    estado_bloqueo,
    finalizar_emergencia,
    parvulos_para_comunicado,
    registrar_evento,
)
from docente.models import Asistencia, Parvulo


def _destino(periodo):
    return url_con_periodo(reverse('administrador:emergencia'), periodo)


def _mensaje_por_defecto(emergencia):
    if emergencia is not None:
        return (
            f'Estimado/a {{nombre}}: se declaró una emergencia de tipo '
            f'{emergencia.get_tipo_emergencia_display()} en el establecimiento. '
            'Estamos aplicando el protocolo de seguridad. Le informaremos cuando '
            'la situación esté controlada.'
        )
    return (
        'Estimado/a {nombre}: el establecimiento se encuentra aplicando su '
        'protocolo de seguridad. Le informaremos cuando la situación esté controlada.'
    )


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def emergencia_panel_view(request):
    """Panel único de emergencia: estado, bloqueo, contactos y comunicaciones."""
    periodo = resolver_periodo(request)
    emergencia = emergencia_activa()
    estado = estado_bloqueo()

    q = (request.GET.get('q') or '').strip()
    sala_filtro = (request.GET.get('sala') or '').strip()
    solo_presentes_param = request.GET.get('solo_presentes')
    solo_presentes = (
        solo_presentes_param == '1'
        if solo_presentes_param is not None
        else bool(emergencia)
    )

    consulta = (
        Parvulo.objects.filter(activo=True)
        .select_related('apoderado_titular', 'sala')
        .prefetch_related('autorizaciones_retiro__apoderado')
    )
    if sala_filtro:
        consulta = consulta.filter(sala_id=sala_filtro)
    if q:
        consulta = consulta.filter(
            Q(nombre__icontains=q)
            | Q(apellido__icontains=q)
            | Q(rut__icontains=q)
        )
    if solo_presentes:
        consulta = consulta.filter(
            asistencias__fecha=timezone.localdate(),
            asistencias__estado=Asistencia.EstadosAsistencia.PRESENTE,
        ).distinct()

    contacto_editando = None
    editar_id = (request.GET.get('editar_contacto') or '').strip()
    if editar_id.isdigit():
        contacto_editando = ContactoEmergenciaDirectorio.objects.filter(
            pk=int(editar_id)
        ).first()

    context = {
        'emergencia': emergencia,
        'estado_bloqueo': estado,
        'aforo_presente': aforo_presente(),
        'parvulos': consulta.order_by('apellido', 'nombre'),
        'salas': salas_choices(),
        'q': q,
        'sala_filtro': sala_filtro,
        'solo_presentes': solo_presentes,
        'contactos_directorio': ContactoEmergenciaDirectorio.objects.all(),
        'contacto_editando': contacto_editando,
        'comunicaciones': (
            ComunicacionEmergencia.objects.select_related(
                'parvulo', 'contacto', 'creado_por'
            )[:20]
        ),
        'historial_emergencias': (
            EmergenciaPISE.objects.select_related(
                'activado_por', 'finalizada_por'
            )[:10]
        ),
        'historial_bloqueos': (
            BloqueoAsistencia.objects.select_related(
                'creado_por', 'levantado_por'
            )[:10]
        ),
        'declarar_form': DeclararEmergenciaForm(),
        'finalizar_form': FinalizarEmergenciaForm(),
        'bloqueo_form': BloqueoAsistenciaForm(),
        'contacto_form': (
            ContactoEmergenciaDirectorioForm(instance=contacto_editando)
            if contacto_editando
            else ContactoEmergenciaDirectorioForm()
        ),
        'comunicado_form': ComunicadoEmergenciaForm(
            initial={'mensaje': _mensaje_por_defecto(emergencia)}
        ),
        'periodo_seleccionado': periodo,
    }
    return render(request, 'administrador/emergencia.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def declarar_emergencia_view(request):
    periodo = resolver_periodo(request)
    form = DeclararEmergenciaForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Revisa los datos de la emergencia.')
        return redirect(_destino(periodo))

    try:
        emergencia = declarar_emergencia(
            request.user,
            form.cleaned_data['tipo_emergencia'],
            form.cleaned_data.get('descripcion') or '',
            bloquear_asistencia=form.cleaned_data.get('bloquear_asistencia', False),
            periodo=periodo,
        )
    except ValueError as error:
        messages.error(request, str(error))
        return redirect(_destino(periodo))

    messages.success(
        request,
        f'Emergencia declarada: {emergencia.get_tipo_emergencia_display()}.',
    )
    return redirect(_destino(periodo))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def finalizar_emergencia_view(request, emergencia_id):
    periodo = resolver_periodo(request)
    emergencia = get_object_or_404(EmergenciaPISE, pk=emergencia_id)
    form = FinalizarEmergenciaForm(request.POST)
    desbloquear = form.is_valid() and form.cleaned_data.get('desbloquear', False)
    try:
        finalizar_emergencia(
            request.user, emergencia, desbloquear=desbloquear, periodo=periodo
        )
    except ValueError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, 'Emergencia finalizada correctamente.')
    return redirect(_destino(periodo))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def bloquear_asistencia_view(request):
    periodo = resolver_periodo(request)
    form = BloqueoAsistenciaForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Revisa el motivo del bloqueo.')
        return redirect(_destino(periodo))

    bloquear_asistencia_dia(
        request.user,
        motivo=form.cleaned_data['motivo'],
        detalle=form.cleaned_data.get('detalle') or '',
        periodo=periodo,
    )
    messages.warning(request, 'La asistencia de hoy quedó bloqueada.')
    return redirect(_destino(periodo))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def desbloquear_asistencia_view(request):
    periodo = resolver_periodo(request)
    bloqueo = desbloquear_asistencia_dia(request.user, periodo=periodo)
    emergencia = emergencia_activa()
    if emergencia is not None and emergencia.bloquea_asistencia:
        emergencia.bloquea_asistencia = False
        emergencia.save(update_fields=['bloquea_asistencia'])
    if bloqueo is None and emergencia is None:
        messages.info(request, 'La asistencia ya estaba habilitada para hoy.')
    else:
        messages.success(request, 'La asistencia de hoy quedó habilitada.')
    return redirect(_destino(periodo))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def contacto_directorio_guardar_view(request):
    periodo = resolver_periodo(request)
    contacto_id = (request.POST.get('contacto_id') or '').strip()
    contacto = None
    if contacto_id.isdigit():
        contacto = get_object_or_404(
            ContactoEmergenciaDirectorio, pk=int(contacto_id)
        )

    form = ContactoEmergenciaDirectorioForm(request.POST, instance=contacto)
    if not form.is_valid():
        messages.error(request, 'Revisa los datos del contacto.')
        return redirect(_destino(periodo))

    guardado = form.save(commit=False)
    if contacto is None:
        guardado.creado_por = request.user
    guardado.actualizado_por = request.user
    guardado.save()

    registrar_evento(
        request.user,
        EventoAuditoria.Acciones.CONTACTO_EMERGENCIA,
        (
            f'Contacto {"actualizado" if contacto else "creado"}: '
            f'{guardado.nombre} · {guardado.telefono}'
        ),
        periodo,
    )
    messages.success(request, 'Directorio de emergencia actualizado.')
    return redirect(_destino(periodo))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def contacto_directorio_estado_view(request, contacto_id):
    periodo = resolver_periodo(request)
    contacto = get_object_or_404(ContactoEmergenciaDirectorio, pk=contacto_id)
    contacto.activo = not contacto.activo
    contacto.actualizado_por = request.user
    contacto.save(update_fields=['activo', 'actualizado_por', 'actualizado'])
    registrar_evento(
        request.user,
        EventoAuditoria.Acciones.CONTACTO_EMERGENCIA,
        (
            f'Contacto {"activado" if contacto.activo else "desactivado"}: '
            f'{contacto.nombre}'
        ),
        periodo,
    )
    messages.success(request, 'Estado del contacto actualizado.')
    return redirect(_destino(periodo))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def contacto_parvulo_editar_view(request, parvulo_id):
    periodo = resolver_periodo(request)
    parvulo = get_object_or_404(
        Parvulo.objects.select_related('apoderado_titular'), pk=parvulo_id
    )
    titular = parvulo.apoderado_titular
    inicial = {
        'contacto_emergencia_nombre': parvulo.contacto_emergencia_nombre,
        'contacto_emergencia_telefono': parvulo.contacto_emergencia_telefono,
        'contacto_emergencia_parentesco': parvulo.contacto_emergencia_parentesco,
        'titular_telefono': titular.telefono_contacto if titular else '',
    }

    if request.method == 'POST':
        form = ContactoParvuloEmergenciaForm(request.POST)
        if form.is_valid():
            datos = form.cleaned_data
            parvulo.contacto_emergencia_nombre = datos['contacto_emergencia_nombre']
            parvulo.contacto_emergencia_telefono = datos[
                'contacto_emergencia_telefono'
            ]
            parvulo.contacto_emergencia_parentesco = datos[
                'contacto_emergencia_parentesco'
            ]
            parvulo.save(
                update_fields=[
                    'contacto_emergencia_nombre',
                    'contacto_emergencia_telefono',
                    'contacto_emergencia_parentesco',
                ]
            )

            if titular is not None and datos['titular_telefono']:
                titular.telefono_contacto = datos['titular_telefono']
                titular.save(update_fields=['telefono_contacto'])

            registrar_evento(
                request.user,
                EventoAuditoria.Acciones.CONTACTO_EMERGENCIA,
                (
                    f'Contactos de {parvulo.nombre} {parvulo.apellido} '
                    f'actualizados: {parvulo.contacto_emergencia_telefono}'
                ),
                periodo,
            )
            messages.success(request, 'Contactos del párvulo actualizados.')
            return redirect(_destino(periodo))
        messages.error(request, 'Revisa los datos del contacto.')
    else:
        form = ContactoParvuloEmergenciaForm(initial=inicial)

    return render(
        request,
        'administrador/emergencia_contacto.html',
        {
            'parvulo': parvulo,
            'titular': titular,
            'form': form,
            'periodo_seleccionado': periodo,
        },
    )


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def preparar_comunicado_view(request):
    periodo = resolver_periodo(request)
    form = ComunicadoEmergenciaForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Revisa los datos del comunicado.')
        return redirect(_destino(periodo))

    alcance = form.cleaned_data['alcance']
    parvulos = parvulos_para_comunicado(
        alcance,
        sala=form.cleaned_data.get('sala') or None,
        parvulo=form.cleaned_data.get('parvulo'),
    )
    contactos = contactos_para_comunicado(alcance)
    creadas = crear_comunicado(
        request.user,
        emergencia=emergencia_activa(),
        mensaje=form.cleaned_data['mensaje'],
        canal=form.cleaned_data['canal'],
        parvulos=parvulos,
        contactos_directorio=contactos,
        periodo=periodo,
    )
    if creadas:
        messages.success(
            request,
            f'Comunicado preparado para {creadas} destinatario(s). '
            'Puedes gestionarlo desde la lista de comunicaciones.',
        )
    else:
        messages.warning(
            request,
            'No se encontraron destinatarios con teléfono para ese alcance.',
        )
    return redirect(_destino(periodo))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def comunicacion_estado_view(request, comunicacion_id):
    periodo = resolver_periodo(request)
    comunicacion = get_object_or_404(
        ComunicacionEmergencia, pk=comunicacion_id
    )
    estado = (request.POST.get('estado') or '').strip()
    if estado not in {
        ComunicacionEmergencia.Estados.MANUAL,
        ComunicacionEmergencia.Estados.ENVIADO,
        ComunicacionEmergencia.Estados.CANCELADO,
    }:
        messages.error(request, 'Estado de comunicación no válido.')
        return redirect(_destino(periodo))

    comunicacion.estado = estado
    if estado == ComunicacionEmergencia.Estados.ENVIADO:
        comunicacion.enviado_en = timezone.now()
    comunicacion.save(update_fields=['estado', 'enviado_en'])
    messages.success(request, 'Comunicación actualizada.')
    return redirect(_destino(periodo))
