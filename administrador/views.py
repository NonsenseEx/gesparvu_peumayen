import secrets

from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django_otp import devices_for_user
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from .models import (
    EventoAuditoria,
    Usuario,
    PeriodoEscolar,
    Sala,
    periodo_activo,
    salas_choices,
)
from .periodos import resolver_periodo, activar_periodo, url_con_periodo
from .forms import (
    RegistroApoderadoForm,
    UsuarioAdminCreateForm,
    UsuarioAdminUpdateForm,
    ParvuloAdminForm,
)
from .mixins import rol_requerido
from .validators import formatear_rut
from apoderado.models import Apoderado, AutorizacionRetiro
from apoderado.services import generar_imagen_qr_base64
from docente.models import Parvulo, Asistencia, Novedad

from .kpis import (
    asistencia_del_periodo,
    informacion_importante_del_periodo,
    retiros_por_tipo,
)


ROLES_GESTIONADOS = [
    Usuario.Roles.DOCENTE,
    Usuario.Roles.APODERADO,
    Usuario.Roles.RECEPCION,
]

DESTINOS_USUARIOS = {
    'docentes': 'administrador:docentes',
    'apoderados': 'administrador:apoderados',
}

# Destino natural al cerrar un período: solo avanza dentro de cada nivel.
# Los saltos entre niveles quedan a criterio de la administración.
PROMOCION_SUGERIDA = {
    '1': '2',
    '3': '4', '4': '5', '5': '6',
    '7': '8', '8': '9', '9': '10', '10': 'EGRESO',
}
EGRESO = 'EGRESO'


# -----------------------------------------------------------------------------
# Utilidades: conserva el listado desde el que se gestionó cada usuario.
def _destino_gestion_usuarios(request):
    """Devuelve la vista a la que volver después de crear o editar un usuario."""
    origen = request.POST.get('origen') or request.GET.get('origen')
    return DESTINOS_USUARIOS.get(origen, 'administrador:usuarios')


def redireccion_por_rol(user):
    """Devuelve la URL del panel principal según el rol del usuario."""
    if user.is_superuser or user.rol == Usuario.Roles.ADMINISTRADOR:
        return reverse('administrador:dashboard')
    if user.rol == Usuario.Roles.APODERADO or hasattr(user, 'perfil_apoderado'):
        return reverse('apoderado:dashboard')
    if user.rol == Usuario.Roles.DOCENTE:
        return reverse('docente:dashboard')
    if user.rol == Usuario.Roles.RECEPCION:
        return reverse('recepcion:dashboard')
    return reverse('administrador:dashboard')


def _usuario_con_2fa(user):
    """Indica si el usuario tiene un dispositivo TOTP confirmado."""
    return TOTPDevice.objects.filter(user=user, confirmed=True).exists()


# -----------------------------------------------------------------------------
# Recuperación de contraseña: throttle básico y auditoría del cambio efectivo.
class PasswordResetRequestView(auth_views.PasswordResetView):
    """Limita solicitudes repetidas sin revelar si la cuenta existe."""

    def form_valid(self, form):
        identificador = (form.cleaned_data.get('email') or '').strip().lower()
        cabecera = self.request.META.get('HTTP_X_FORWARDED_FOR', '')
        ip = (
            cabecera.split(',', 1)[0].strip()
            if cabecera
            else self.request.META.get('REMOTE_ADDR') or 'sin-ip'
        )
        clave_cache = f'password-reset:{ip}:{identificador}'
        intentos = cache.get(clave_cache, 0)
        if intentos >= 5:
            return HttpResponseRedirect(self.get_success_url())
        cache.set(clave_cache, intentos + 1, 3600)
        return super().form_valid(form)


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    """Registra en auditoría que el enlace fue usado con éxito."""

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        EventoAuditoria.objects.create(
            usuario=self.user,
            accion=EventoAuditoria.Acciones.PASSWORD_RESET,
            detalle='Contraseña restablecida mediante enlace de recuperación',
        )
        return respuesta


def landing_view(request):
    """Página pública de presentación de la guardería."""
    # --- DATOS EDITABLES DE LA GUARDERÍA (reemplaza por los datos reales) ---
    info_guarderia = {
        'nombre': 'Guardería y Jardín Infantil Peumayén',
        'lema': 'Un lugar para crecer, jugar y aprender',
        'descripcion': (
            'Somos un espacio educativo y de cuidado infantil que acompaña a niñas y '
            'niños en sus primeros años, promoviendo el juego, la exploración y el '
            'desarrollo integral en un ambiente seguro y afectuoso.'
        ),
        'direccion': 'Av. Los Aromos 1234, Ñuñoa, Santiago',
        'referencia': 'A pasos del Parque Peumayén, con acceso expedito y estacionamiento.',
        'telefono': '+56 2 2345 6789',
        'email': 'contacto@peumayen.cl',
        'horario_semana': 'Lunes a viernes, 07:30 a 19:00 hrs',
        'horario_extra': 'Servicio de extensión horaria disponible previa inscripción.',
        # Reemplaza esta URL por el enlace de embed de tu dirección real en Google Maps.
        'mapa_embed_url': 'https://www.google.com/maps?q=%C3%91u%C3%B1oa,Santiago,Chile&output=embed',
    }
    return render(request, 'landing.html', {'info': info_guarderia})


def login_view(request):
    """Maneja la autenticación de usuarios."""
    if request.user.is_authenticated:
        return redirect(redireccion_por_rol(request.user))

    if request.method == 'POST':
        # Procesamiento del formulario de inicio de sesión
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)

        if user is None and username:
            username_normalizado = formatear_rut(username)
            if username_normalizado and username_normalizado != username:
                user = authenticate(request, username=username_normalizado, password=password)
        
        if user is not None:
            if _usuario_con_2fa(user):
                # Autenticación incompleta: todavía no se llama a login().
                request.session['dos_factores_pendiente'] = {
                    'user_id': user.pk,
                    'backend': getattr(
                        user, 'backend', 'django.contrib.auth.backends.ModelBackend'
                    ),
                    'remember_me': bool(request.POST.get('remember_me')),
                    'intentos': 0,
                }
                return redirect('administrador:verificar_2fa')

            login(request, user)
            if request.POST.get('remember_me'):
                request.session.set_expiry(settings.SESSION_COOKIE_AGE)
            else:
                request.session.set_expiry(0)
            return redirect(redireccion_por_rol(user))
        else:
            messages.error(request, 'Usuario o contraseña incorrectos.')

    return render(request, 'administrador/login.html')


# -----------------------------------------------------------------------------
# Segundo factor: verificación obligatoria sólo para usuarios que lo activaron.
def verificar_2fa_view(request):
    """Completa el login con un código TOTP o uno de respaldo."""
    if request.user.is_authenticated:
        return redirect(redireccion_por_rol(request.user))

    pendiente = request.session.get('dos_factores_pendiente')
    if not pendiente:
        return redirect('administrador:login')

    user = Usuario.objects.filter(pk=pendiente.get('user_id'), is_active=True).first()
    if user is None:
        request.session.pop('dos_factores_pendiente', None)
        return redirect('administrador:login')

    if request.method == 'POST':
        codigo = (request.POST.get('codigo') or '').strip()
        valido = any(
            dispositivo.verify_token(codigo)
            for dispositivo in devices_for_user(user, confirmed=True)
        )
        if valido:
            login(request, user, backend=pendiente.get('backend') or 'django.contrib.auth.backends.ModelBackend')
            if pendiente.get('remember_me'):
                request.session.set_expiry(settings.SESSION_COOKIE_AGE)
            else:
                request.session.set_expiry(0)
            request.session.pop('dos_factores_pendiente', None)
            EventoAuditoria.objects.create(
                usuario=user,
                accion=EventoAuditoria.Acciones.LOGIN,
                detalle='Inicio de sesión verificado con segundo factor',
            )
            return redirect(redireccion_por_rol(user))

        intentos = int(pendiente.get('intentos', 0)) + 1
        pendiente['intentos'] = intentos
        EventoAuditoria.objects.create(
            usuario=user,
            accion=EventoAuditoria.Acciones.DOS_FACTORES_FALLIDO,
            detalle=f'Intento {intentos} de verificación con segundo factor',
        )
        if intentos >= 5:
            request.session.pop('dos_factores_pendiente', None)
            messages.error(request, 'Demasiados intentos fallidos. Inicia sesión nuevamente.')
            return redirect('administrador:login')
        request.session['dos_factores_pendiente'] = pendiente
        messages.error(request, 'El código no es válido. Intenta nuevamente.')

    return render(request, 'administrador/verificar_2fa.html', {'usuario': user})


@login_required
def seguridad_2fa_view(request):
    """Alta, confirmación, códigos de respaldo y baja del segundo factor."""
    user = request.user
    dispositivo = TOTPDevice.objects.filter(user=user, confirmed=True).first()
    borrador = None
    if dispositivo is None:
        borrador_id = request.session.get('dos_factores_borrador')
        if borrador_id:
            borrador = TOTPDevice.objects.filter(
                user=user, pk=borrador_id, confirmed=False
            ).first()
    codigos = request.session.pop('dos_factores_codigos', None)

    if request.method == 'POST':
        accion = request.POST.get('accion')

        if accion == 'generar':
            if borrador is None:
                borrador = TOTPDevice.objects.create(
                    user=user, name='GESPARVU', confirmed=False
                )
                request.session['dos_factores_borrador'] = borrador.pk
            return redirect('administrador:seguridad_2fa')

        if accion == 'confirmar':
            if borrador is None:
                messages.error(request, 'Primero genera el código QR.')
            else:
                codigo = (request.POST.get('codigo') or '').strip()
                if borrador.verify_token(codigo):
                    borrador.confirmed = True
                    borrador.save(update_fields=['confirmed'])
                    respaldo, _ = StaticDevice.objects.get_or_create(
                        user=user, name='Respaldo'
                    )
                    respaldo.token_set.all().delete()
                    codigos = [secrets.token_hex(5).upper() for _ in range(8)]
                    for codigo_respaldo in codigos:
                        StaticToken.objects.create(
                            device=respaldo, token=codigo_respaldo
                        )
                    request.session.pop('dos_factores_borrador', None)
                    request.session['dos_factores_codigos'] = codigos
                    EventoAuditoria.objects.create(
                        usuario=user,
                        accion=EventoAuditoria.Acciones.DOS_FACTORES_ACTIVAR,
                        detalle='Segundo factor TOTP activado con 8 códigos de respaldo',
                    )
                    messages.success(request, 'Segundo factor activado correctamente.')
                else:
                    messages.error(request, 'El código no coincide con el QR.')
            return redirect('administrador:seguridad_2fa')

        if accion == 'desactivar':
            password = request.POST.get('password') or ''
            codigo = (request.POST.get('codigo') or '').strip()
            if not user.check_password(password):
                messages.error(request, 'La contraseña actual no es correcta.')
            else:
                valido = any(
                    disp.verify_token(codigo)
                    for disp in devices_for_user(user, confirmed=True)
                )
                if valido:
                    TOTPDevice.objects.filter(user=user).delete()
                    StaticDevice.objects.filter(user=user).delete()
                    request.session.pop('dos_factores_borrador', None)
                    EventoAuditoria.objects.create(
                        usuario=user,
                        accion=EventoAuditoria.Acciones.DOS_FACTORES_DESACTIVAR,
                        detalle='Segundo factor desactivado por el usuario',
                    )
                    messages.success(request, 'Segundo factor desactivado.')
                else:
                    messages.error(request, 'El código de verificación no es válido.')
            return redirect('administrador:seguridad_2fa')

    context = {
        'dispositivo': dispositivo,
        'borrador': borrador,
        'qr_base64': generar_imagen_qr_base64(borrador.config_url) if borrador else None,
        'uri_config': borrador.config_url if borrador else None,
        'codigos': codigos,
        'respaldos_disponibles': StaticToken.objects.filter(
            device__user=user
        ).count() if dispositivo else 0,
    }
    return render(request, 'administrador/seguridad_2fa.html', context)


def registro_view(request):
    """Registro público de nuevos apoderados."""
    if request.user.is_authenticated:
        return redirect(redireccion_por_rol(request.user))

    if request.method == 'POST':
        form = RegistroApoderadoForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, 'Cuenta creada correctamente. ¡Bienvenido!')
            return redirect('apoderado:dashboard')
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = RegistroApoderadoForm()

    return render(request, 'administrador/registro.html', {'form': form})

# -----------------------------------------------------------------------------
# Resumen por sala: matrícula y asistencia de hoy agrupadas por nivel y sala.
def _resumen_salas(periodo=None):
    """Resumen de las salas; los presentes usan la sala guardada en cada registro."""
    presentes = {}
    asistencias = Asistencia.objects.filter(
        fecha=timezone.localdate(),
        estado=Asistencia.EstadosAsistencia.PRESENTE,
    )
    if periodo is not None:
        asistencias = asistencias.filter(periodo=periodo)
    catalogo = {sala.pk: sala.nivel for sala in Sala.objects.all()}
    for sala_registro, sala_actual, total in asistencias.values_list(
        'sala', 'parvulo__sala'
    ).annotate(total=Count('parvulo_id', distinct=True)):
        sala_id = sala_registro or sala_actual
        nivel = catalogo.get(sala_id)
        if nivel:
            presentes[(nivel, sala_id)] = total

    etiquetas_nivel = dict(Usuario.NivelesSala.choices)
    salas = []
    for sala in Sala.objects.all():
        nivel = sala.nivel
        parvulos = Parvulo.objects.filter(
            activo=True, sala_nivel=nivel, sala=sala.pk
        )
        matriculados = parvulos.count()
        presentes_hoy = presentes.get((nivel, sala.pk), 0)
        salas.append({
            'nivel': nivel,
            'nivel_etiqueta': etiquetas_nivel.get(nivel, nivel),
            'sala': sala.pk,
            'nombre': str(sala),
            'activa': sala.activa,
            'matriculados_count': matriculados,
            'presentes_count': presentes_hoy,
            'porcentaje': round(presentes_hoy / matriculados * 100) if matriculados else 0,
            'educadora': Usuario.objects.filter(
                rol=Usuario.Roles.DOCENTE,
                sala=sala.pk,
                is_active=True,
            ).first(),
            'parvulos': parvulos.order_by('apellido', 'nombre'),
        })
    return salas


@login_required
def dashboard_view(request):
    """Panel general de administración con datos reales de la base de datos."""
    periodo = resolver_periodo(request)

    total_parvulos = Parvulo.objects.filter(activo=True).count()
    asistentes_hoy = Asistencia.objects.filter(
        fecha=timezone.localdate(),
        estado=Asistencia.EstadosAsistencia.PRESENTE,
    ).values('parvulo_id').distinct().count()
    asistencia_hoy = (
        round((asistentes_hoy / total_parvulos) * 100) if total_parvulos else 0
    )
    docentes_activos = Usuario.objects.filter(
        rol=Usuario.Roles.DOCENTE,
        is_active=True,
    ).count()
    alertas_activas = Parvulo.objects.exclude(detalles_medicos='').count()

    salas = _resumen_salas(periodo)
    niveles_resumen = []
    for valor, etiqueta in Usuario.NivelesSala.choices:
        salas_del_nivel = [sala for sala in salas if sala['nivel'] == valor]
        matriculados_nivel = sum(
            sala['matriculados_count'] for sala in salas_del_nivel
        )
        niveles_resumen.append({
            'nivel': valor,
            'etiqueta': etiqueta,
            'salas': len(salas_del_nivel),
            'matriculados': matriculados_nivel,
            'porcentaje': (
                round(matriculados_nivel / total_parvulos * 100)
                if total_parvulos else 0
            ),
        })

    context = {
        'total_parvulos': total_parvulos,
        'asistencia_hoy': asistencia_hoy,
        'docentes_activos': docentes_activos,
        'alertas_activas': alertas_activas,
        'retiros_kpi': retiros_por_tipo(periodo),
        'asistencia_periodo_kpi': asistencia_del_periodo(periodo),
        'informacion_kpi': informacion_importante_del_periodo(periodo),
        'salas': salas,
        'niveles_resumen': niveles_resumen,
        'hoy': timezone.localdate(),
        'periodo_seleccionado': periodo,
    }
    return render(request, 'administrador/dashboard.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def periodos_view(request):
    """Panel ejecutivo de períodos escolares con volumen de registros por período."""
    periodos = list(
        PeriodoEscolar.objects.annotate(
            asistencias_count=Count('asistencias', distinct=True),
            retiros_count=Count('retiros', distinct=True),
            novedades_count=Count('novedades', distinct=True),
            observaciones_count=Count('observaciones_personales', distinct=True),
        ).order_by('-anio', '-semestre')
    )
    vigente = periodo_activo()
    clave_vigente = (vigente.anio, vigente.semestre) if vigente else None

    for periodo in periodos:
        clave = (periodo.anio, periodo.semestre)
        if clave_vigente is None:
            periodo.estado = 'Sin activo'
        elif clave == clave_vigente:
            periodo.estado = 'Activo'
        elif clave < clave_vigente:
            periodo.estado = 'Histórico'
        else:
            periodo.estado = 'Futuro'

    context = {
        'periodos': periodos,
        'periodo_vigente': vigente,
        'total_periodos': len(periodos),
        'periodos_historicos': sum(1 for p in periodos if p.estado == 'Histórico'),
        'periodos_futuros': sum(1 for p in periodos if p.estado == 'Futuro'),
        'admin_periodo_add_url': reverse('admin:administrador_periodoescolar_add'),
    }
    return render(request, 'administrador/periodos.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def periodo_activar_view(request, periodo_id):
    """Activa un período desde el panel; los nuevos registros usarán ese período."""
    periodo = get_object_or_404(PeriodoEscolar, pk=periodo_id)
    activar_periodo(periodo)
    messages.success(request, f'Período {periodo.etiqueta} activado correctamente.')
    return redirect('administrador:periodos')


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def promocion_view(request):
    """Promueve párvulos activos de una sala a la siguiente, con egreso opcional."""
    periodo = resolver_periodo(request)
    destinos = salas_choices(solo_activas=True)
    etiquetas = dict(destinos)
    origen = (request.GET.get('sala') or request.POST.get('sala') or '').strip()
    if origen not in etiquetas:
        origen = ''

    if request.method == 'POST':
        if not origen:
            messages.error(request, 'Selecciona una sala de origen.')
            return redirect(url_con_periodo(
                reverse('administrador:promocion'), periodo
            ))

        cambios = []
        with transaction.atomic():
            parvulos = Parvulo.objects.filter(
                activo=True, sala=origen
            ).select_related('sala')
            for parvulo in parvulos:
                destino = (request.POST.get(f'destino_{parvulo.pk}') or '').strip()
                if not destino or destino == (parvulo.sala_id or ''):
                    continue

                if destino == EGRESO:
                    parvulo.activo = False
                    parvulo.save(update_fields=['activo'])
                    detalle = (
                        f'{parvulo.nombre} {parvulo.apellido} ({parvulo.rut}) · '
                        f'egreso desde sala {origen}'
                    )
                elif destino in etiquetas:
                    sala_destino = Sala.objects.get(pk=destino)
                    parvulo.sala = sala_destino
                    parvulo.sala_nivel = sala_destino.nivel
                    parvulo.activo = True
                    parvulo.save(
                        update_fields=['sala', 'sala_nivel', 'activo']
                    )
                    detalle = (
                        f'{parvulo.nombre} {parvulo.apellido} ({parvulo.rut}) · '
                        f'sala {origen} → {destino}'
                    )
                else:
                    continue

                EventoAuditoria.objects.create(
                    usuario=request.user,
                    accion=EventoAuditoria.Acciones.PROMOCION_PARVULOS,
                    parvulo=parvulo,
                    detalle=detalle,
                    ip=request.META.get('REMOTE_ADDR'),
                    periodo=periodo_activo(),
                )
                cambios.append(detalle)

        if cambios:
            messages.success(
                request,
                f'Promoción aplicada a {len(cambios)} párvulo(s). '
                'El histórico de asistencia, retiros y anotaciones se conservó.',
            )
        else:
            messages.info(request, 'No hubo cambios para aplicar.')
        return redirect(url_con_periodo(
            reverse('administrador:promocion'), periodo, sala=origen
        ))

    filas = []
    if origen:
        parvulos = Parvulo.objects.filter(
            activo=True, sala=origen
        ).select_related('sala', 'apoderado_titular').order_by('apellido', 'nombre')
        for parvulo in parvulos:
            sugerido = PROMOCION_SUGERIDA.get(str(parvulo.sala_id), '')
            if sugerido != EGRESO and sugerido not in etiquetas:
                sugerido = ''
            filas.append({
                'parvulo': parvulo,
                'sugerido': sugerido,
                'destinos': destinos,
            })

    return render(request, 'administrador/promocion.html', {
        'filas': filas,
        'destinos': destinos,
        'salas': salas_choices(),
        'sala_origen': origen,
        'origen_etiqueta': etiquetas.get(origen, ''),
        'egreso': EGRESO,
        'total_filas': len(filas),
        'periodo_seleccionado': periodo,
    })


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def docentes_lista_view(request):
    """Listado de docentes con filtros por nivel, sala y estado."""
    busqueda = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '')
    nivel = request.GET.get('nivel', '')
    sala = request.GET.get('sala', '')

    docentes = Usuario.objects.filter(
        rol=Usuario.Roles.DOCENTE,
        is_superuser=False,
    ).order_by('sala_nivel', 'sala', 'first_name', 'last_name')

    if busqueda:
        docentes = docentes.filter(
            Q(first_name__icontains=busqueda)
            | Q(last_name__icontains=busqueda)
            | Q(rut__icontains=busqueda)
            | Q(email__icontains=busqueda)
        )
    if estado == 'activos':
        docentes = docentes.filter(is_active=True)
    elif estado == 'inactivos':
        docentes = docentes.filter(is_active=False)
    if nivel in dict(Parvulo.Niveles.choices):
        docentes = docentes.filter(sala_nivel=nivel)
    if sala in dict(salas_choices()):
        docentes = docentes.filter(sala=sala)

    context = {
        'docentes': docentes,
        'niveles': Parvulo.Niveles.choices,
        'salas': salas_choices(),
        'busqueda': busqueda,
        'estado_seleccionado': estado,
        'nivel_seleccionado': nivel,
        'sala_seleccionada': sala,
        'total_docentes': docentes.count(),
    }
    return render(request, 'administrador/docentes.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def apoderados_lista_view(request):
    """Separa titulares y autorizados con sus relaciones y poder de retiro."""
    busqueda = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '')
    tipo = request.GET.get('tipo', '')

    perfiles = Apoderado.objects.select_related('usuario').prefetch_related(
        'hijos_a_cargo',
        'hijos_a_cargo__terceros_autorizados',
        'parvulos_autorizados',
        'parvulos_autorizados__apoderado_titular',
    ).order_by('nombres', 'apellidos')

    if busqueda:
        perfiles = perfiles.filter(
            Q(nombres__icontains=busqueda)
            | Q(apellidos__icontains=busqueda)
            | Q(rut__icontains=busqueda)
            | Q(usuario__email__icontains=busqueda)
        )
    if estado == 'activos':
        perfiles = perfiles.filter(usuario__is_active=True)
    elif estado == 'inactivos':
        perfiles = perfiles.filter(usuario__is_active=False)
    if tipo in ('titular', 'autorizado'):
        perfiles = perfiles.filter(es_titular=(tipo == 'titular'))

    titulares = []
    autorizados = []

    for perfil in perfiles:
        hijos = list(perfil.hijos_a_cargo.all())
        parvulos_autorizados = list(perfil.parvulos_autorizados.all())
        datos = {
            'perfil': perfil,
            'usuario': perfil.usuario,
            'hijos': hijos,
            'parvulos_autorizados': parvulos_autorizados,
        }

        if perfil.es_titular:
            autorizados_por_parvulo = {}
            for parvulo in hijos:
                for tercero in parvulo.terceros_autorizados.all():
                    item = autorizados_por_parvulo.setdefault(
                        tercero.pk, {'apoderado': tercero, 'parvulos': []}
                    )
                    item['parvulos'].append(parvulo)
            datos['autorizados'] = list(autorizados_por_parvulo.values())
            titulares.append(datos)
        else:
            titulares_relacionados = {}
            for parvulo in parvulos_autorizados:
                titular = parvulo.apoderado_titular
                item = titulares_relacionados.setdefault(
                    titular.pk, {'titular': titular, 'parvulos': []}
                )
                item['parvulos'].append(parvulo)
            datos['titulares'] = list(titulares_relacionados.values())
            autorizados.append(datos)

    context = {
        'titulares': titulares,
        'autorizados': autorizados,
        'busqueda': busqueda,
        'estado_seleccionado': estado,
        'tipo_seleccionado': tipo,
        'total_titulares': len(titulares),
        'total_autorizados': len(autorizados),
    }
    return render(request, 'administrador/apoderados.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def usuarios_lista_view(request):
    """Listado y búsqueda de apoderados, docentes y recepción."""
    busqueda = request.GET.get('q', '').strip()
    rol_seleccionado = request.GET.get('rol', '')
    estado = request.GET.get('estado', '')

    usuarios = Usuario.objects.filter(
        rol__in=ROLES_GESTIONADOS,
        is_superuser=False,
    ).order_by('rol', 'first_name', 'last_name')

    if busqueda:
        usuarios = usuarios.filter(
            Q(first_name__icontains=busqueda)
            | Q(last_name__icontains=busqueda)
            | Q(rut__icontains=busqueda)
            | Q(email__icontains=busqueda)
            | Q(username__icontains=busqueda)
        )

    if rol_seleccionado in ROLES_GESTIONADOS:
        usuarios = usuarios.filter(rol=rol_seleccionado)

    if estado == 'activos':
        usuarios = usuarios.filter(is_active=True)
    elif estado == 'inactivos':
        usuarios = usuarios.filter(is_active=False)

    context = {
        'usuarios': usuarios,
        'roles_disponibles': [
            (valor, etiqueta)
            for valor, etiqueta in Usuario.Roles.choices
            if valor in ROLES_GESTIONADOS
        ],
        'busqueda': busqueda,
        'rol_seleccionado': rol_seleccionado,
        'estado_seleccionado': estado,
        'total_usuarios': usuarios.count(),
    }
    return render(request, 'administrador/usuarios_lista.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def usuario_crear_view(request):
    """Crea una cuenta de apoderado, docente o recepción."""
    if request.method == 'POST':
        form = UsuarioAdminCreateForm(request.POST, request.FILES)
        if form.is_valid():
            usuario = form.save()
            messages.success(
                request,
                f'Usuario {usuario.get_full_name()} creado correctamente.',
            )
            return redirect(_destino_gestion_usuarios(request))
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = UsuarioAdminCreateForm()

    return render(
        request,
        'administrador/usuario_form.html',
        {
            'form': form,
            'modo': 'crear',
            'origen': request.GET.get('origen', '') or request.POST.get('origen', ''),
        },
    )


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def usuario_editar_view(request, user_id):
    """Edita datos, rol y opcionalmente la contraseña de un usuario."""
    usuario = get_object_or_404(
        Usuario,
        pk=user_id,
        rol__in=ROLES_GESTIONADOS,
        is_superuser=False,
    )

    if request.method == 'POST':
        form = UsuarioAdminUpdateForm(request.POST, request.FILES, instance=usuario)
        if form.is_valid():
            usuario = form.save()
            messages.success(
                request,
                f'Usuario {usuario.get_full_name()} actualizado correctamente.',
            )
            return redirect(_destino_gestion_usuarios(request))
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = UsuarioAdminUpdateForm(instance=usuario)

    return render(
        request,
        'administrador/usuario_form.html',
        {
            'form': form,
            'modo': 'editar',
            'usuario': usuario,
            'origen': request.GET.get('origen', '') or request.POST.get('origen', ''),
        },
    )


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def usuario_desactivar_view(request, user_id):
    """Desactiva una cuenta conservando todo su historial."""
    usuario = get_object_or_404(
        Usuario,
        pk=user_id,
        rol__in=ROLES_GESTIONADOS,
        is_superuser=False,
    )
    if usuario == request.user:
        messages.error(request, 'No puedes desactivar tu propia cuenta.')
    elif not usuario.is_active:
        messages.info(request, 'La cuenta ya estaba desactivada.')
    else:
        usuario.is_active = False
        usuario.save(update_fields=['is_active'])
        messages.success(
            request,
            f'Usuario {usuario.get_full_name()} desactivado. Su historial se conserva.',
        )
    return redirect(_destino_gestion_usuarios(request))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def usuario_activar_view(request, user_id):
    """Reactiva una cuenta previamente desactivada."""
    usuario = get_object_or_404(
        Usuario,
        pk=user_id,
        rol__in=ROLES_GESTIONADOS,
        is_superuser=False,
    )
    if usuario.is_active:
        messages.info(request, 'La cuenta ya estaba activa.')
    else:
        usuario.is_active = True
        usuario.save(update_fields=['is_active'])
        messages.success(
            request,
            f'Usuario {usuario.get_full_name()} reactivado correctamente.',
        )
    return redirect(_destino_gestion_usuarios(request))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def parvulos_lista_view(request):
    """Listado y búsqueda de párvulos con acceso a sus fichas."""
    busqueda = request.GET.get('q', '').strip()
    nivel_seleccionado = request.GET.get('nivel', '')
    sala_seleccionada = request.GET.get('sala', '')

    parvulos = Parvulo.objects.select_related('apoderado_titular').order_by(
        'sala_nivel', 'sala', 'apellido', 'nombre'
    )

    if busqueda:
        parvulos = parvulos.filter(
            Q(nombre__icontains=busqueda)
            | Q(apellido__icontains=busqueda)
            | Q(rut__icontains=busqueda)
            | Q(apoderado_titular__nombres__icontains=busqueda)
            | Q(apoderado_titular__apellidos__icontains=busqueda)
            | Q(apoderado_titular__rut__icontains=busqueda)
        )

    if nivel_seleccionado in dict(Parvulo.Niveles.choices):
        parvulos = parvulos.filter(sala_nivel=nivel_seleccionado)

    if sala_seleccionada in dict(salas_choices()):
        parvulos = parvulos.filter(sala=sala_seleccionada)

    context = {
        'parvulos': parvulos,
        'niveles': Parvulo.Niveles.choices,
        'salas': salas_choices(),
        'busqueda': busqueda,
        'nivel_seleccionado': nivel_seleccionado,
        'sala_seleccionada': sala_seleccionada,
        'total_parvulos': parvulos.count(),
    }
    return render(request, 'administrador/parvulos_lista.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def parvulo_crear_view(request):
    """Crea la ficha de un párvulo."""
    if request.method == 'POST':
        form = ParvuloAdminForm(request.POST, request.FILES)
        if form.is_valid():
            parvulo = form.save()
            messages.success(
                request,
                f'Ficha de {parvulo.nombre} {parvulo.apellido} creada correctamente.',
            )
            return redirect('administrador:parvulos')
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = ParvuloAdminForm()

    return render(
        request,
        'administrador/parvulo_form.html',
        {'form': form, 'modo': 'crear'},
    )


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def parvulo_editar_view(request, parvulo_id):
    """Edita la ficha de un párvulo."""
    parvulo = get_object_or_404(Parvulo, pk=parvulo_id)

    if request.method == 'POST':
        form = ParvuloAdminForm(request.POST, request.FILES, instance=parvulo)
        if form.is_valid():
            parvulo = form.save()
            messages.success(
                request,
                f'Ficha de {parvulo.nombre} {parvulo.apellido} actualizada correctamente.',
            )
            return redirect('administrador:parvulos')
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = ParvuloAdminForm(instance=parvulo)

    return render(
        request,
        'administrador/parvulo_form.html',
        {'form': form, 'modo': 'editar', 'parvulo': parvulo},
    )


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def autorizados_admin_view(request, parvulo_id):
    """Consulta y revoca autorizaciones de retiro desde administración."""
    parvulo = get_object_or_404(Parvulo, pk=parvulo_id)

    if request.method == 'POST':
        autorizacion = AutorizacionRetiro.objects.filter(
            pk=request.POST.get('revocar'), parvulo=parvulo
        ).first()
        if autorizacion is not None and not autorizacion.revocada:
            autorizacion.revocada = True
            autorizacion.fecha_revocacion = timezone.now()
            autorizacion.motivo_revocacion = 'Revocada por administración'
            autorizacion.save(update_fields=[
                'revocada', 'fecha_revocacion', 'motivo_revocacion'
            ])
            EventoAuditoria.objects.create(
                usuario=request.user,
                accion=EventoAuditoria.Acciones.BAJA_AUTORIZADO,
                parvulo=parvulo,
                detalle=f'Autorizado {autorizacion.apoderado.rut} revocado por administración',
            )
            messages.success(
                request,
                f'Autorización de {autorizacion.apoderado.nombres} revocada.',
            )
        return redirect('administrador:autorizados_parvulo', parvulo_id=parvulo.pk)

    context = {
        'parvulo': parvulo,
        'autorizaciones': AutorizacionRetiro.objects.filter(parvulo=parvulo)
        .select_related('apoderado')
        .order_by('apoderado__nombres', 'apoderado__apellidos'),
    }
    return render(request, 'administrador/autorizados_parvulo.html', context)


def logout_view(request):
    """Cierra la sesión del usuario y lo redirige a la landing pública."""
    logout(request)
    return redirect('administrador:landing')