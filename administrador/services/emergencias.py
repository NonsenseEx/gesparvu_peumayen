"""Servicios del módulo de emergencia: declaración, bloqueo y comunicaciones."""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.utils import timezone

from administrador.models import (
    BloqueoAsistencia,
    ComunicacionEmergencia,
    ContactoEmergenciaDirectorio,
    EmergenciaPISE,
    EventoAuditoria,
    periodo_activo,
)
from apoderado.models import Apoderado
from apoderado.notificaciones_service import notificar_emergencia
from docente.models import Asistencia, Parvulo
from notificaciones.models import Mensaje
from notificaciones.servicios import serializar


def emergencia_activa():
    """Devuelve la emergencia vigente, si existe."""
    return (
        EmergenciaPISE.objects.filter(finalizada=False)
        .select_related('activado_por', 'sala', 'periodo')
        .order_by('-fecha_hora_inicio')
        .first()
    )


def bloqueo_de_fecha(fecha=None):
    """Bloqueo manual/emergencia activo para una fecha."""
    return (
        BloqueoAsistencia.objects.filter(
            fecha=fecha or timezone.localdate(), activo=True
        )
        .select_related('emergencia', 'creado_por')
        .first()
    )


def estado_bloqueo(fecha=None):
    """Indica si el marcaje está bloqueado y por qué.

    La fuente de verdad es ``BloqueoAsistencia`` activo para la fecha.
    La emergencia activa se expone aparte para el banner/contexto.
    """
    fecha = fecha or timezone.localdate()
    bloqueo = bloqueo_de_fecha(fecha)
    emergencia = emergencia_activa()
    return {
        'bloqueado': bool(bloqueo),
        'bloqueo': bloqueo,
        'emergencia': emergencia,
    }


def asistencia_bloqueada(fecha=None):
    """Atajo booleano para las vistas de marcaje."""
    return estado_bloqueo(fecha)['bloqueado']


def aforo_presente(fecha=None):
    """Párvulos distintos con asistencia PRESENTE en la fecha."""
    return (
        Asistencia.objects.filter(
            fecha=fecha or timezone.localdate(),
            estado=Asistencia.EstadosAsistencia.PRESENTE,
        )
        .values('parvulo_id')
        .distinct()
        .count()
    )


def destinatarios_apoderados():
    """Titulares con cuenta para recibir notificaciones in-app."""
    return list(
        Apoderado.objects.filter(
            usuario__isnull=False,
            hijos_a_cargo__activo=True,
        )
        .distinct()
        .order_by('apellidos', 'nombres')
    )


def publicar_aviso_global(usuario, texto, periodo=None):
    """Publica un aviso global por el chat interno existente."""
    aviso = Mensaje.objects.create(
        autor=usuario,
        destinatario=None,
        tipo=Mensaje.Tipos.GLOBAL,
        sala='global',
        contenido=texto,
        periodo=periodo or periodo_activo(),
    )
    canal = get_channel_layer()
    if canal is not None:
        async_to_sync(canal.group_send)(
            'chat_global',
            {'type': 'chat_message', 'mensaje': serializar(aviso, usuario)},
        )
    return aviso


def registrar_evento(usuario, accion, detalle='', periodo=None):
    """Escribe un evento de auditoría del módulo de emergencia."""
    return EventoAuditoria.objects.create(
        usuario=usuario,
        accion=accion,
        detalle=detalle,
        periodo=periodo or periodo_activo(),
    )


@transaction.atomic
def declarar_emergencia(
    usuario,
    tipo,
    descripcion='',
    *,
    bloquear_asistencia=True,
    alcance=EmergenciaPISE.Alcances.ESTABLECIMIENTO,
    sala=None,
    periodo=None,
):
    """Declara una emergencia, bloquea el día y avisa al personal y apoderados."""
    if EmergenciaPISE.objects.select_for_update().filter(finalizada=False).exists():
        raise ValueError('Ya existe una emergencia activa.')

    periodo = periodo or periodo_activo()
    emergencia = EmergenciaPISE.objects.create(
        activado_por=usuario,
        tipo_emergencia=tipo,
        aforo_al_evacuar=aforo_presente(),
        alcance=alcance,
        sala=sala if alcance == EmergenciaPISE.Alcances.SALA else None,
        bloquea_asistencia=bloquear_asistencia,
        observaciones=descripcion.strip(),
        periodo=periodo,
    )

    if bloquear_asistencia:
        bloquear_asistencia_dia(
            usuario,
            fecha=timezone.localdate(),
            motivo=BloqueoAsistencia.Motivos.EMERGENCIA,
            detalle=descripcion.strip(),
            emergencia=emergencia,
            periodo=periodo,
        )

    publicar_aviso_global(
        usuario,
        f'EMERGENCIA: {emergencia.get_tipo_emergencia_display()}. '
        f'{descripcion.strip() or "Sigue las instrucciones del protocolo."}',
        periodo,
    )
    notificar_emergencia(
        emergencia,
        'inicio',
        destinatarios_apoderados(),
        actor=usuario,
    )
    registrar_evento(
        usuario,
        EventoAuditoria.Acciones.EMERGENCIA_INICIO,
        (
            f'Emergencia {emergencia.get_tipo_emergencia_display()} '
            f'declarada. Aforo: {emergencia.aforo_al_evacuar or 0}. '
            f'Asistencia bloqueada: {"sí" if bloquear_asistencia else "no"}. '
            f'{descripcion.strip()}'
        ).strip(),
        periodo,
    )
    return emergencia


@transaction.atomic
def finalizar_emergencia(usuario, emergencia, *, desbloquear=True, periodo=None):
    """Finaliza una emergencia y, opcionalmente, libera la asistencia del día."""
    emergencia = EmergenciaPISE.objects.select_for_update().get(pk=emergencia.pk)
    if emergencia.finalizada:
        raise ValueError('La emergencia ya estaba finalizada.')

    periodo = periodo or emergencia.periodo or periodo_activo()
    emergencia.finalizada = True
    emergencia.finalizada_en = timezone.now()
    emergencia.finalizada_por = usuario
    emergencia.save(
        update_fields=['finalizada', 'finalizada_en', 'finalizada_por']
    )

    if desbloquear:
        desbloquear_asistencia_dia(
            usuario,
            fecha=timezone.localdate(),
            emergencia=emergencia,
            periodo=periodo,
        )

    publicar_aviso_global(
        usuario,
        f'Emergencia finalizada: {emergencia.get_tipo_emergencia_display()}. '
        'El establecimiento retoma sus actividades.',
        periodo,
    )
    notificar_emergencia(
        emergencia,
        'fin',
        destinatarios_apoderados(),
        actor=usuario,
    )
    registrar_evento(
        usuario,
        EventoAuditoria.Acciones.EMERGENCIA_FIN,
        (
            f'Emergencia {emergencia.get_tipo_emergencia_display()} finalizada. '
            f'Asistencia liberada: {"sí" if desbloquear else "no"}.'
        ),
        periodo,
    )
    return emergencia


@transaction.atomic
def bloquear_asistencia_dia(
    usuario,
    *,
    fecha=None,
    motivo=BloqueoAsistencia.Motivos.EMERGENCIA,
    detalle='',
    emergencia=None,
    periodo=None,
    registrar=True,
):
    """Activa el bloqueo de una fecha, reutilizando el registro si existe."""
    fecha = fecha or timezone.localdate()
    bloqueo, _ = BloqueoAsistencia.objects.update_or_create(
        fecha=fecha,
        defaults={
            'motivo': motivo,
            'detalle': detalle.strip(),
            'emergencia': emergencia,
            'activo': True,
            'levantado_por': None,
            'levantado_en': None,
            'creado_por': usuario,
            'periodo': periodo or periodo_activo(),
        },
    )
    if registrar:
        registrar_evento(
            usuario,
            EventoAuditoria.Acciones.ASISTENCIA_BLOQUEO,
            f'Asistencia bloqueada para {fecha}. {detalle.strip()}'.strip(),
            periodo or bloqueo.periodo,
        )
    return bloqueo


@transaction.atomic
def desbloquear_asistencia_dia(
    usuario,
    *,
    fecha=None,
    emergencia=None,
    periodo=None,
    registrar=True,
):
    """Levanta el bloqueo activo de una fecha.

    Si se entrega una emergencia, solo se levanta el bloqueo generado por ella;
    un bloqueo manual independiente se conserva.
    """
    fecha = fecha or timezone.localdate()
    consulta = BloqueoAsistencia.objects.select_for_update().filter(
        fecha=fecha, activo=True
    )
    if emergencia is not None:
        consulta = consulta.filter(emergencia=emergencia)
    bloqueo = consulta.first()
    if bloqueo is None:
        return None

    bloqueo.activo = False
    bloqueo.levantado_por = usuario
    bloqueo.levantado_en = timezone.now()
    bloqueo.save(update_fields=['activo', 'levantado_por', 'levantado_en'])
    if registrar:
        registrar_evento(
            usuario,
            EventoAuditoria.Acciones.ASISTENCIA_LIBERADA,
            f'Asistencia habilitada para {fecha}.',
            periodo or bloqueo.periodo,
        )
    return bloqueo


def _telefonos_de_parvulo(parvulo):
    """Teléfonos únicos del titular y del contacto de emergencia."""
    candidatos = []
    titular = getattr(parvulo, 'apoderado_titular', None)
    if titular is not None:
        candidatos.append(
            (
                f'{titular.nombres} {titular.apellidos}'.strip(),
                titular.telefono_contacto,
            )
        )
    if parvulo.contacto_emergencia_telefono:
        candidatos.append(
            (
                parvulo.contacto_emergencia_nombre
                or f'Contacto de emergencia de {parvulo.nombre}',
                parvulo.contacto_emergencia_telefono,
            )
        )

    vistos = set()
    for nombre, telefono in candidatos:
        telefono = (telefono or '').strip()
        if not telefono or telefono in vistos:
            continue
        vistos.add(telefono)
        yield nombre.strip(), telefono


def crear_comunicado(
    usuario,
    *,
    emergencia,
    mensaje,
    canal=ComunicacionEmergencia.Canales.WHATSAPP,
    parvulos=None,
    contactos_directorio=None,
    periodo=None,
):
    """Crea la cola de comunicaciones en modo manual/pendiente.

    No envía nada por sí solo: deja los registros listos para copiar, abrir
    WhatsApp/llamada o para que un proveedor externo los procese más adelante.
    """
    mensaje = (mensaje or '').strip()
    if not mensaje:
        return 0

    periodo = periodo or emergencia.periodo or periodo_activo()
    estado = (
        ComunicacionEmergencia.Estados.MANUAL
        if canal != ComunicacionEmergencia.Canales.EMAIL
        else ComunicacionEmergencia.Estados.PENDIENTE
    )
    creadas = 0

    for parvulo in parvulos or []:
        for nombre, telefono in _telefonos_de_parvulo(parvulo):
            texto = (
                mensaje.replace('{nombre}', nombre)
                .replace('{parvulo}', f'{parvulo.nombre} {parvulo.apellido}'.strip())
            )
            ComunicacionEmergencia.objects.create(
                emergencia=emergencia,
                parvulo=parvulo,
                destinatario_nombre=nombre,
                destinatario_telefono=telefono,
                canal=canal,
                mensaje=texto,
                estado=estado,
                proveedor='manual',
                creado_por=usuario,
                periodo=periodo,
            )
            creadas += 1

    for contacto in contactos_directorio or []:
        texto = mensaje.replace('{nombre}', contacto.nombre).replace(
            '{parvulo}', contacto.institucion or ''
        )
        ComunicacionEmergencia.objects.create(
            emergencia=emergencia,
            contacto=contacto,
            destinatario_nombre=contacto.nombre,
            destinatario_telefono=contacto.telefono,
            destinatario_email=contacto.email,
            canal=canal,
            mensaje=texto,
            estado=estado,
            proveedor='manual',
            creado_por=usuario,
            periodo=periodo,
        )
        creadas += 1

    if creadas:
        registrar_evento(
            usuario,
            EventoAuditoria.Acciones.COMUNICADO_PREP,
            f'{creadas} comunicacion(es) preparadas por {canal}.',
            periodo,
        )
    return creadas


def parvulos_para_comunicado(scope, *, sala=None, parvulo=None):
    """Resuelve el alcance del comunicado a una lista de párvulos."""
    consulta = Parvulo.objects.filter(activo=True).select_related(
        'apoderado_titular'
    )
    if scope == 'PRESENTES':
        consulta = consulta.filter(
            asistencias__fecha=timezone.localdate(),
            asistencias__estado=Asistencia.EstadosAsistencia.PRESENTE,
        ).distinct()
    elif scope == 'SALA' and sala:
        consulta = consulta.filter(sala_id=sala)
    elif scope == 'PARVULO' and parvulo is not None:
        consulta = consulta.filter(pk=parvulo.pk)
    return list(consulta.order_by('apellido', 'nombre'))


def contactos_para_comunicado(scope):
    """Contactos institucionales activos cuando el alcance es el directorio."""
    if scope != 'DIRECTORIO':
        return []
    return list(
        ContactoEmergenciaDirectorio.objects.filter(activo=True).order_by(
            'orden', 'nombre'
        )
    )
