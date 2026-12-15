import calendar
import secrets
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.contrib import messages
from django import forms
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseRedirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_POST
from django_otp import devices_for_user
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from .models import (
    EventoAuditoria,
    ImportacionUsuarios,
    Usuario,
    PeriodoEscolar,
    Sala,
    periodo_activo,
    salas_choices,
    etiqueta_nacionalidad,
)
from .periodos import resolver_periodo, activar_periodo, url_con_periodo
from .forms import (
    ImportarUsuariosForm,
    RegistroApoderadoForm,
    UsuarioAdminCreateForm,
    UsuarioAdminUpdateForm,
    ParvuloAdminForm,
    validar_password_estricta,
)
from .mixins import rol_requerido
from .validators import formatear_rut
from apoderado.models import Apoderado, AutorizacionRetiro
from apoderado.notificaciones_service import (
    notificar_alta_autorizado,
    notificar_cambio_titular,
    notificar_cuenta_creada,
    notificar_ficha_actualizada,
    notificar_perfil_actualizado,
    notificar_revocacion_autorizado,
)
from apoderado.services import generar_imagen_qr_base64
from docente.models import Parvulo, Asistencia, Novedad

from .services.importacion_usuarios import (
    aplicar_importacion,
    generar_plantilla,
    generar_resultado,
    parsear_archivo,
    validar_filas,
)
from .services import cuentas as servicio_cuentas
from .kpis import (
    asistencia_del_periodo,
    informacion_importante_del_periodo,
    retiros_por_tipo,
)


ROLES_GESTIONADOS = [
    Usuario.Roles.ADMINISTRADOR,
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

MESES_AUDITORIA = [
    'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
]

# Cómo se muestra cada acción al personal no técnico.
AUDITORIA_ETIQUETAS = {
    'LOGIN': 'Inicio de sesión',
    'RETIRAR_QR': 'Retiro con QR',
    'RETIRAR_MANUAL': 'Retiro manual',
    'EDITAR_FICHA': 'Edición de ficha',
    'ALTA_AUTORIZADO': 'Autorización registrada',
    'BAJA_AUTORIZADO': 'Autorización revocada',
    'QR_RECHAZADO': 'QR rechazado',
    'ASISTENCIA_MASIVA': 'Asistencia registrada',
    'DESHACER_ASISTENCIA': 'Asistencia deshecha',
    'RETIRAR_ANOTACION': 'Anotación retirada',
    'RESTAURAR_ANOTACION': 'Anotación restaurada',
    'ACUSAR_ANOTACION': 'Anotación acusada por el titular',
    'PROMOCION_PARVULOS': 'Cambio de sala',
    'PASSWORD_RESET': 'Cambio de contraseña',
    '2FA_ACTIVAR': 'Verificación activada',
    '2FA_DESACTIVAR': 'Verificación desactivada',
    '2FA_FALLIDO': 'Intento de verificación fallido',
    'CUENTA_CONFIRMADA': 'Cuenta confirmada',
    'SUSPENSION_CUENTA': 'Cuenta suspendida',
    'DESACTIVACION_CUENTA': 'Cuenta desactivada',
    'REACTIVACION_CUENTA': 'Cuenta reactivada',
    'CUENTA_ELIMINADA': 'Cuenta eliminada',
    'EMERGENCIA_INICIO': 'Emergencia declarada',
    'EMERGENCIA_FIN': 'Emergencia finalizada',
    'ASISTENCIA_BLOQUEO': 'Asistencia bloqueada',
    'ASISTENCIA_LIBERADA': 'Asistencia habilitada',
    'CONTACTO_EMERGENCIA': 'Contacto de emergencia editado',
    'COMUNICADO_PREP': 'Comunicado de emergencia preparado',
}
AUDITORIA_REQUIERE_ATENCION = {
    'QR_RECHAZADO', '2FA_FALLIDO', 'BAJA_AUTORIZADO', 'EMERGENCIA_INICIO',
}
AUDITORIA_CAMBIO_IMPORTANTE = {
    'PASSWORD_RESET', 'PROMOCION_PARVULOS', '2FA_ACTIVAR', '2FA_DESACTIVAR',
    'CUENTA_CONFIRMADA', 'DESHACER_ASISTENCIA', 'RETIRAR_ANOTACION',
    'RESTAURAR_ANOTACION', 'SUSPENSION_CUENTA', 'DESACTIVACION_CUENTA',
    'REACTIVACION_CUENTA', 'EMERGENCIA_FIN', 'ASISTENCIA_BLOQUEO',
    'ASISTENCIA_LIBERADA', 'CONTACTO_EMERGENCIA', 'COMUNICADO_PREP',
    'CUENTA_ELIMINADA',
}
AUDITORIA_DETALLE_MAX = 180
AUDITORIA_POR_PAGINA = 50
AUDITORIA_MAX_IMPRESION = 1000

CONFIRMACION_GRACIA_DIAS = 30
CONFIRMACION_VENTANA_CORTE_DIAS = 7
SESION_CONFIRMACION_KEY = 'confirmacion_cuenta_pendiente'
SESION_ACTIVACION_KEY = 'activacion_cuenta_pendiente'


# -----------------------------------------------------------------------------
# Auditoría: semanas fijas del mes y filas listas para mostrar.
def _semana_del_mes(fecha):
    """Semanas de 7 días contadas desde el día 1 (máximo 5)."""
    return min(5, (fecha.day - 1) // 7 + 1)


def _rango_semana(anio, mes, semana):
    """Devuelve (inicio, fin exclusivo, etiqueta) para una semana del mes."""
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    if semana == 0:
        inicio = date(anio, mes, 1)
        fin = date(anio, mes, ultimo_dia) + timedelta(days=1)
        return inicio, fin, f'01 al {ultimo_dia:02d}'

    dia_inicio = 1 + (semana - 1) * 7
    if semana == 5 and ultimo_dia < dia_inicio:
        # Febrero de 28 días: la semana 5 existe en el selector pero no tiene días.
        inicio = date(anio, mes, ultimo_dia) + timedelta(days=1)
        return inicio, inicio, 'sin días'

    dia_fin = min(dia_inicio + 6, ultimo_dia)
    inicio = date(anio, mes, dia_inicio)
    fin = date(anio, mes, dia_fin) + timedelta(days=1)
    return inicio, fin, f'{dia_inicio:02d} al {dia_fin:02d}'


def _momento_del_dia(fecha, fin=False):
    """Convierte una date local en datetime consciente para filtrar la BD."""
    hora = time.max if fin else time.min
    return timezone.make_aware(
        datetime.combine(fecha, hora), timezone.get_current_timezone()
    )


def _url_auditoria(parametros):
    return reverse('administrador:auditoria') + '?' + urlencode(parametros)


def _fila_auditoria(evento):
    fecha_local = timezone.localtime(evento.fecha_hora)
    detalle = evento.detalle or ''
    accion = evento.accion
    if accion in AUDITORIA_REQUIERE_ATENCION:
        color = 'danger'
    elif accion in AUDITORIA_CAMBIO_IMPORTANTE:
        color = 'warning'
    else:
        color = 'primary'
    return {
        'evento': evento,
        'semana': _semana_del_mes(fecha_local.date()),
        'fecha': fecha_local,
        'accion_etiqueta': AUDITORIA_ETIQUETAS.get(accion, evento.get_accion_display()),
        'color': color,
        'quien': (
            evento.usuario.get_full_name() or evento.usuario.username
        ) if evento.usuario_id else 'Sistema',
        'rut': evento.usuario.rut if evento.usuario_id else '',
        'parvulo': str(evento.parvulo) if evento.parvulo_id else '—',
        'ip': evento.ip or '—',
        'detalle': detalle or '—',
        'detalle_corto': (
            detalle[:AUDITORIA_DETALLE_MAX].rstrip() + '…'
            if len(detalle) > AUDITORIA_DETALLE_MAX else detalle or '—'
        ),
        'expandible': len(detalle) > AUDITORIA_DETALLE_MAX,
    }


# -----------------------------------------------------------------------------
# Verificación semestral de cuentas: correo + 2FA sólo si el usuario la activó.
def _cortes_del_anio(anio):
    return (date(anio, 7, 31), date(anio, 12, 31))


def _siguiente_corte(fecha):
    """Primer 31/07 o 31/12 estrictamente posterior a la fecha dada."""
    for corte in _cortes_del_anio(fecha.year):
        if corte > fecha:
            return corte
    return date(fecha.year + 1, 7, 31)


def _corte_mas_proximo(fecha):
    """Corte vigente: el de la fecha actual si aún no pasó."""
    for corte in _cortes_del_anio(fecha.year):
        if fecha <= corte:
            return corte
    return date(fecha.year + 1, 7, 31)


def _fecha_de_referencia(valor):
    if not valor:
        return None
    if timezone.is_aware(valor):
        return timezone.localtime(valor).date()
    if isinstance(valor, datetime):
        return valor.date()
    return valor


def _fecha_limite_confirmacion(usuario, hoy=None):
    """Primera fecha en que se exige confirmar: mes de gracia o corte semestral."""
    hoy = hoy or timezone.localdate()
    ancla = (
        _fecha_de_referencia(usuario.ultima_confirmacion)
        or _fecha_de_referencia(usuario.date_joined)
        or hoy
    )
    # Si se confirmó justo en un corte, esa confirmación ya sirve para el
    # semestre siguiente: no se vuelve a pedir a los pocos días.
    if ancla in _cortes_del_anio(ancla.year):
        return _siguiente_corte(ancla)
    gracia = ancla + timedelta(days=CONFIRMACION_GRACIA_DIAS)
    return min(gracia, _siguiente_corte(hoy))


def _requiere_confirmacion(usuario, hoy=None):
    if not usuario.is_active:
        return False
    hoy = hoy or timezone.localdate()
    return hoy >= _fecha_limite_confirmacion(usuario, hoy)


def _ancla_confirmacion(usuario, hoy=None):
    """Evita pedir otra confirmación si se confirmó cerca del corte."""
    hoy = hoy or timezone.localdate()
    corte = _corte_mas_proximo(hoy)
    if 0 <= (corte - hoy).days <= CONFIRMACION_VENTANA_CORTE_DIAS:
        return _momento_del_dia(corte, fin=True)
    return timezone.now()


def _enviar_confirmacion(usuario, request):
    """Envía el enlace de confirmación; devuelve False si está limitado."""
    if not usuario.email:
        return False
    clave_cache = f'confirmacion-cuenta:{usuario.pk}'
    intentos = cache.get(clave_cache, 0)
    if intentos >= 3:
        return False
    cache.set(clave_cache, intentos + 1, 3600)

    uidb64 = urlsafe_base64_encode(force_bytes(usuario.pk))
    token = default_token_generator.make_token(usuario)
    ruta = reverse(
        'administrador:confirmar_cuenta_token',
        kwargs={'uidb64': uidb64, 'token': token},
    )
    contexto = {
        'user': usuario,
        'confirmation_url': request.build_absolute_uri(ruta),
        'fecha_limite': _fecha_limite_confirmacion(usuario),
    }
    mensaje = render_to_string('administrador/confirmacion_cuenta_email.txt', contexto)
    send_mail(
        'Confirma tu cuenta de GESPARVU Peumayén',
        mensaje,
        settings.DEFAULT_FROM_EMAIL,
        [usuario.email],
    )
    return True


def _dejar_confirmacion_pendiente(request, usuario, backend, remember_me):
    request.session[SESION_CONFIRMACION_KEY] = {
        'user_id': usuario.pk,
        'backend': backend or 'django.contrib.auth.backends.ModelBackend',
        'remember_me': bool(remember_me),
    }
    request.session.pop('dos_factores_pendiente', None)
    _enviar_confirmacion(usuario, request)


def _dejar_activacion_pendiente(request, usuario, backend, remember_me):
    """Deja la sesión a la espera del cambio de clave temporal."""
    request.session[SESION_ACTIVACION_KEY] = {
        'user_id': usuario.pk,
        'backend': backend or 'django.contrib.auth.backends.ModelBackend',
        'remember_me': bool(remember_me),
    }
    request.session.pop('dos_factores_pendiente', None)
    request.session.pop(SESION_CONFIRMACION_KEY, None)


# -----------------------------------------------------------------------------
# Utilidades: conserva el listado desde el que se gestionó cada usuario.
def _destino_gestion_usuarios(request):
    """Devuelve la vista a la que volver después de crear o editar un usuario."""
    origen = request.POST.get('origen') or request.GET.get('origen')
    return DESTINOS_USUARIOS.get(origen, 'administrador:usuarios')


def redireccion_por_rol(user):
    """Devuelve la URL del panel principal seg?n el rol del usuario."""
    if user.rol == Usuario.Roles.ADMINISTRADOR:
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
        self.user.password_temporal = False
        self.user.activacion_solicitada = False
        self.user.save(update_fields=[
            'password_temporal', 'activacion_solicitada'
        ])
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
            backend = getattr(
                user, 'backend', 'django.contrib.auth.backends.ModelBackend'
            )
            if settings.HABILITAR_2FA and _usuario_con_2fa(user):
                # Autenticación incompleta: todavía no se llama a login().
                request.session['dos_factores_pendiente'] = {
                    'user_id': user.pk,
                    'backend': backend,
                    'remember_me': bool(request.POST.get('remember_me')),
                    'intentos': 0,
                }
                return redirect('administrador:verificar_2fa')

            if user.password_temporal:
                _dejar_activacion_pendiente(
                    request, user, backend, request.POST.get('remember_me')
                )
                return redirect('administrador:activar_cuenta')

            if _requiere_confirmacion(user):
                _dejar_confirmacion_pendiente(
                    request,
                    user,
                    backend,
                    request.POST.get('remember_me'),
                )
                return redirect('administrador:confirmar_cuenta')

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

    if not settings.HABILITAR_2FA:
        request.session.pop('dos_factores_pendiente', None)
        return redirect('administrador:login')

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
            backend = pendiente.get('backend') or 'django.contrib.auth.backends.ModelBackend'
            remember_me = pendiente.get('remember_me')
            if user.password_temporal:
                request.session.pop('dos_factores_pendiente', None)
                _dejar_activacion_pendiente(request, user, backend, remember_me)
                return redirect('administrador:activar_cuenta')
            if _requiere_confirmacion(user):
                request.session.pop('dos_factores_pendiente', None)
                _dejar_confirmacion_pendiente(request, user, backend, remember_me)
                return redirect('administrador:confirmar_cuenta')

            login(request, user, backend=backend)
            if remember_me:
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


# -----------------------------------------------------------------------------
# Verificación semestral: la sesión queda pendiente hasta confirmar por correo.
def confirmar_cuenta_view(request, uidb64=None, token=None):
    """Confirma que la cuenta sigue activa mediante un enlace válido por 1 hora."""
    if request.user.is_authenticated:
        return redirect(redireccion_por_rol(request.user))

    pendiente = request.session.get(SESION_CONFIRMACION_KEY)
    if not pendiente:
        return redirect('administrador:login')

    usuario = Usuario.objects.filter(pk=pendiente.get('user_id'), is_active=True).first()
    if usuario is None:
        request.session.pop(SESION_CONFIRMACION_KEY, None)
        messages.error(request, 'La cuenta ya no está disponible. Inicia sesión nuevamente.')
        return redirect('administrador:login')

    def completar(detalle):
        usuario.ultima_confirmacion = _ancla_confirmacion(usuario)
        usuario.save(update_fields=['ultima_confirmacion'])
        EventoAuditoria.objects.create(
            usuario=usuario,
            accion=EventoAuditoria.Acciones.CUENTA_CONFIRMADA,
            detalle=detalle,
        )
        backend = pendiente.get('backend') or 'django.contrib.auth.backends.ModelBackend'
        login(request, usuario, backend=backend)
        request.session.set_expiry(
            settings.SESSION_COOKIE_AGE if pendiente.get('remember_me') else 0
        )
        request.session.pop(SESION_CONFIRMACION_KEY, None)
        request.session.pop('dos_factores_pendiente', None)
        messages.success(request, 'Cuenta confirmada. Ya puedes usar el sistema.')
        return redirect(redireccion_por_rol(usuario))

    if uidb64 and token:
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
        except (TypeError, ValueError, UnicodeDecodeError):
            uid = None
        if (
            str(usuario.pk) == str(uid)
            and default_token_generator.check_token(usuario, token)
        ):
            detalle = 'Cuenta confirmada mediante enlace de correo'
            if settings.HABILITAR_2FA and _usuario_con_2fa(usuario):
                detalle += ' (con segundo factor activo)'
            return completar(detalle)
        messages.error(request, 'El enlace no es válido o ya venció. Solicita uno nuevo.')

    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion == 'reenviar':
            if _enviar_confirmacion(usuario, request):
                messages.success(request, 'Te enviamos un nuevo enlace de confirmación.')
            elif not usuario.email:
                messages.warning(
                    request,
                    'Tu cuenta no tiene correo registrado. Pide a un administrador que la confirme.',
                )
            else:
                messages.warning(
                    request,
                    'Ya enviamos varios enlaces. Espera una hora antes de solicitar otro.',
                )
        elif accion == 'confirmar_manual':
            if not (usuario.rol == Usuario.Roles.ADMINISTRADOR):
                raise PermissionDenied('Solo un administrador puede confirmar cuentas manualmente.')
            return completar('Confirmación manual por administrador (sin correo)')

    return render(request, 'administrador/confirmar_cuenta.html', {
        'usuario': usuario,
        'correo': usuario.email or 'sin correo registrado',
        'puede_confirmar_manual': (
            usuario.rol == Usuario.Roles.ADMINISTRADOR
        ),
        'fecha_limite': _fecha_limite_confirmacion(usuario),
        'url_reenviar': reverse('administrador:confirmar_cuenta'),
    })


# -----------------------------------------------------------------------------
# Primer ingreso de cuentas importadas: cambiar la clave temporal o pedir ayuda.
def activar_cuenta_view(request):
    """Permite cambiar la clave temporal antes de completar el login."""
    if request.user.is_authenticated:
        return redirect(redireccion_por_rol(request.user))

    pendiente = request.session.get(SESION_ACTIVACION_KEY)
    if not pendiente:
        return redirect('administrador:login')

    usuario = Usuario.objects.filter(
        pk=pendiente.get('user_id'), is_active=True
    ).first()
    if usuario is None:
        request.session.pop(SESION_ACTIVACION_KEY, None)
        messages.error(request, 'La cuenta ya no está disponible. Inicia sesión nuevamente.')
        return redirect('administrador:login')

    if not usuario.password_temporal:
        request.session.pop(SESION_ACTIVACION_KEY, None)
        messages.info(
            request,
            'Tu cuenta ya fue activada. Inicia sesión con tu nueva contraseña.',
        )
        return redirect('administrador:login')

    if request.method == 'POST':
        accion = request.POST.get('accion')

        if accion == 'solicitar':
            if not usuario.activacion_solicitada:
                usuario.activacion_solicitada = True
                usuario.save(update_fields=['activacion_solicitada'])
            messages.success(
                request,
                'Solicitud enviada. Administración verá tu cuenta como pendiente '
                'y podrá ayudarte a activarla.',
            )
            return redirect('administrador:activar_cuenta')

        if accion == 'cambiar':
            actual = request.POST.get('password_actual') or ''
            nueva = request.POST.get('password1') or ''
            repetir = request.POST.get('password2') or ''

            if not usuario.check_password(actual):
                messages.error(request, 'La contraseña temporal actual no es correcta.')
            elif nueva != repetir:
                messages.error(request, 'Las contraseñas nuevas no coinciden.')
            else:
                try:
                    validar_password_estricta(nueva)
                except ValidationError as error:
                    messages.error(request, ' '.join(error.messages))
                else:
                    usuario.set_password(nueva)
                    usuario.password_temporal = False
                    usuario.activacion_solicitada = False
                    usuario.ultima_confirmacion = _ancla_confirmacion(usuario)
                    usuario.save(update_fields=[
                        'password',
                        'password_temporal',
                        'activacion_solicitada',
                        'ultima_confirmacion',
                    ])
                    EventoAuditoria.objects.create(
                        usuario=usuario,
                        accion=EventoAuditoria.Acciones.PASSWORD_RESET,
                        detalle='Contraseña temporal cambiada en el primer ingreso',
                    )
                    backend = pendiente.get('backend') or (
                        'django.contrib.auth.backends.ModelBackend'
                    )
                    login(request, usuario, backend=backend)
                    request.session.set_expiry(
                        settings.SESSION_COOKIE_AGE
                        if pendiente.get('remember_me') else 0
                    )
                    request.session.pop(SESION_ACTIVACION_KEY, None)
                    return redirect(redireccion_por_rol(usuario))

    return render(request, 'administrador/activar_cuenta.html', {
        'usuario': usuario,
        'activacion_solicitada': usuario.activacion_solicitada,
    })


# -----------------------------------------------------------------------------
# Auditoría amigable: la bitácora se consulta por semanas fijas del mes.
@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def auditoria_view(request):
    """Muestra la bitácora con filtros por mes/semana, paginación e impresión."""
    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get('anio') or hoy.year)
        mes = int(request.GET.get('mes') or hoy.month)
    except (TypeError, ValueError):
        anio, mes = hoy.year, hoy.month
    if not (2000 <= anio <= 2100) or not (1 <= mes <= 12):
        anio, mes = hoy.year, hoy.month

    es_mes_actual = (anio, mes) == (hoy.year, hoy.month)
    semana_cruda = (request.GET.get('semana') or '').strip()
    if semana_cruda == 'todo':
        semana = 0
    else:
        try:
            semana = int(semana_cruda)
        except (TypeError, ValueError):
            semana = _semana_del_mes(hoy) if es_mes_actual else 0
        if semana not in range(0, 6):
            semana = _semana_del_mes(hoy) if es_mes_actual else 0

    inicio, fin, rango_texto = _rango_semana(anio, mes, semana)
    if inicio >= fin:
        # La semana 5 de febrero no tiene días: no debe filtrar marzo.
        eventos = EventoAuditoria.objects.none()
    else:
        eventos = EventoAuditoria.objects.select_related(
            'usuario', 'parvulo'
        ).filter(
            fecha_hora__gte=_momento_del_dia(inicio),
            fecha_hora__lt=_momento_del_dia(fin),
        ).order_by('-fecha_hora')

    total_eventos = eventos.count()
    rechazos_qr = eventos.filter(
        accion=EventoAuditoria.Acciones.QR_RECHAZADO
    ).count()
    fallos_2fa = eventos.filter(
        accion=EventoAuditoria.Acciones.DOS_FACTORES_FALLIDO
    ).count()
    cambios_seguridad = eventos.filter(accion__in=[
        EventoAuditoria.Acciones.BAJA_AUTORIZADO,
        EventoAuditoria.Acciones.PASSWORD_RESET,
        EventoAuditoria.Acciones.CUENTA_CONFIRMADA,
    ]).count()

    def url_de(semana_n, anio_n=None, mes_n=None, pagina=None):
        parametros = {
            'anio': anio_n or anio,
            'mes': mes_n or mes,
            'semana': semana_n,
        }
        if pagina:
            parametros['page'] = pagina
        return _url_auditoria(parametros)

    def mes_desplazado(delta):
        total = anio * 12 + (mes - 1) + delta
        return total // 12, total % 12 + 1

    if semana == 0:
        anio_anterior, mes_anterior = mes_desplazado(-1)
        anio_siguiente, mes_siguiente = mes_desplazado(1)
        anterior_url = url_de(0, anio_anterior, mes_anterior)
        siguiente_url = url_de(0, anio_siguiente, mes_siguiente)
    else:
        if semana > 1:
            anterior_url = url_de(semana - 1)
        else:
            anio_anterior, mes_anterior = mes_desplazado(-1)
            anterior_url = url_de(5, anio_anterior, mes_anterior)
        if semana < 5:
            siguiente_url = url_de(semana + 1)
        else:
            anio_siguiente, mes_siguiente = mes_desplazado(1)
            siguiente_url = url_de(1, anio_siguiente, mes_siguiente)

    todo = request.GET.get('todo') == '1'
    hay_mas = False
    page_obj = None
    pagina_anterior_url = None
    pagina_siguiente_url = None
    if todo:
        filas = [_fila_auditoria(evento) for evento in eventos[:AUDITORIA_MAX_IMPRESION]]
        hay_mas = total_eventos > AUDITORIA_MAX_IMPRESION
    else:
        paginator = Paginator(eventos, AUDITORIA_POR_PAGINA)
        page_obj = paginator.get_page(request.GET.get('page'))
        filas = [_fila_auditoria(evento) for evento in page_obj.object_list]
        if page_obj.has_previous():
            pagina_anterior_url = url_de(semana, pagina=page_obj.previous_page_number())
        if page_obj.has_next():
            pagina_siguiente_url = url_de(semana, pagina=page_obj.next_page_number())

    secciones = []
    for fila in filas:
        if not secciones or secciones[-1]['semana'] != fila['semana']:
            _, _, rango = _rango_semana(anio, mes, fila['semana'])
            secciones.append({
                'semana': fila['semana'],
                'titulo': (
                    f'{MESES_AUDITORIA[mes - 1]} {anio} · '
                    f'Semana {fila["semana"]} ({rango})'
                ),
                'filas': [],
            })
        secciones[-1]['filas'].append(fila)

    meses_opciones = []
    anio_tmp, mes_tmp = hoy.year, hoy.month
    for _ in range(12):
        meses_opciones.append((anio_tmp, mes_tmp, f'{MESES_AUDITORIA[mes_tmp - 1]} {anio_tmp}'))
        mes_tmp -= 1
        if mes_tmp == 0:
            mes_tmp = 12
            anio_tmp -= 1
    meses_opciones.reverse()

    semanas_opciones = [(0, 'Todo el mes')] + [
        (numero, f'Semana {numero} ({_rango_semana(anio, mes, numero)[2]})')
        for numero in range(1, 6)
    ]

    if semana == 0:
        etiqueta_rango = f'{MESES_AUDITORIA[mes - 1]} {anio} · Todo el mes'
    else:
        etiqueta_rango = f'{MESES_AUDITORIA[mes - 1]} {anio} · Semana {semana} ({rango_texto})'

    context = {
        'secciones': secciones,
        'eventos': filas,
        'page_obj': page_obj,
        'pagina_anterior_url': pagina_anterior_url,
        'pagina_siguiente_url': pagina_siguiente_url,
        'por_pagina': AUDITORIA_POR_PAGINA,
        'anio_seleccionado': anio,
        'mes_seleccionado': mes,
        'semana_seleccionada': semana,
        'meses_opciones': meses_opciones,
        'meses_nombres': MESES_AUDITORIA,
        'anios_opciones': sorted(
            {anio_op for anio_op, _, _ in meses_opciones} | {hoy.year},
            reverse=True,
        ),
        'semanas_opciones': semanas_opciones,
        'rango_texto': rango_texto,
        'etiqueta_rango': etiqueta_rango,
        'anterior_url': anterior_url,
        'siguiente_url': siguiente_url,
        'todo_url': url_de(0),
        'normal_url': url_de(semana),
        'print_url': url_de(semana) + '&todo=1',
        'todo': todo,
        'hay_mas': hay_mas,
        'total_eventos': total_eventos,
        'rechazos_qr': rechazos_qr,
        'fallos_2fa': fallos_2fa,
        'cambios_seguridad': cambios_seguridad,
        'max_impresion': AUDITORIA_MAX_IMPRESION,
        'hoy': hoy,
        'generado_en': timezone.now(),
    }
    return render(request, 'administrador/auditoria.html', context)


@login_required
def seguridad_2fa_view(request):
    """Alta, confirmación, códigos de respaldo y baja del segundo factor."""
    if not settings.HABILITAR_2FA:
        messages.info(request, 'La verificación en dos pasos está desactivada.')
        return redirect(redireccion_por_rol(request.user))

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



class AdminPerfilForm(forms.ModelForm):
    password1 = forms.CharField(label="Nueva contraseña", required=False, widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    password2 = forms.CharField(label="Confirmar nueva contraseña", required=False, widget=forms.PasswordInput(attrs={'class': 'form-control'}))

    class Meta:
        model = Usuario
        fields = ['first_name', 'last_name', 'email', 'telefono', 'foto']
        labels = {'first_name': 'Nombres', 'last_name': 'Apellidos', 'email': 'Correo electrónico', 'telefono': 'Teléfono', 'foto': 'Foto de perfil'}
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'telefono': forms.TextInput(attrs={'class': 'form-control'}),
            'foto': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        }

    def clean_password1(self):
        password = self.cleaned_data.get('password1') or ''
        if password:
            validar_password_estricta(password)
        return password

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password1')
        p2 = cleaned.get('password2')
        if p1 and p1 != p2:
            self.add_error('password2', 'Las contraseñas no coinciden.')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password1')
        if password:
            user.set_password(password)
        if commit:
            user.save()
        return user


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def mi_perfil_view(request):
    """Perfil del administrador: permite editar sus datos y foto opcional."""
    if request.method == 'POST':
        form = AdminPerfilForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Tu perfil se actualizó correctamente.')
            return redirect('administrador:mi_perfil')
        messages.error(request, 'Revisa los datos ingresados.')
    else:
        form = AdminPerfilForm(instance=request.user)
    return render(request, 'administrador/mi_perfil.html', {'form': form})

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

    nacionalidades_parvulos = []
    total_parvulos_nac = 0
    for fila in Parvulo.objects.filter(activo=True).values('nacionalidad').annotate(total=Count('id')).order_by('-total', 'nacionalidad'):
        total = fila['total']
        total_parvulos_nac += total
        nacionalidades_parvulos.append({
            'codigo': fila['nacionalidad'] or 'NO_INFORMADA',
            'etiqueta': etiqueta_nacionalidad(fila['nacionalidad'] or 'NO_INFORMADA'),
            'total': total,
        })
    for fila in nacionalidades_parvulos:
        fila['porcentaje'] = round((fila['total'] / total_parvulos_nac) * 100) if total_parvulos_nac else 0

    nacionalidades_apoderados = []
    total_apoderados_nac = 0
    for fila in Apoderado.objects.values('nacionalidad').annotate(total=Count('id')).order_by('-total', 'nacionalidad'):
        total = fila['total']
        total_apoderados_nac += total
        nacionalidades_apoderados.append({
            'codigo': fila['nacionalidad'] or 'NO_INFORMADA',
            'etiqueta': etiqueta_nacionalidad(fila['nacionalidad'] or 'NO_INFORMADA'),
            'total': total,
        })
    for fila in nacionalidades_apoderados:
        fila['porcentaje'] = round((fila['total'] / total_apoderados_nac) * 100) if total_apoderados_nac else 0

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
        'nacionalidades_parvulos': nacionalidades_parvulos,
        'total_parvulos_nac': total_parvulos_nac,
        'nacionalidades_apoderados': nacionalidades_apoderados,
        'total_apoderados_nac': total_apoderados_nac,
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
        eliminada_en__isnull=True,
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
    ).order_by('rol', 'first_name', 'last_name')

    if estado == 'eliminados':
        usuarios = usuarios.filter(eliminada_en__isnull=False)
    else:
        usuarios = usuarios.filter(eliminada_en__isnull=True)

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
        usuarios = usuarios.filter(
            is_active=True,
            password_temporal=False,
            activacion_solicitada=False,
        )
    elif estado == 'suspendidos':
        usuarios = usuarios.filter(
            is_active=False, tipo_baja=Usuario.TiposBaja.SUSPENSION
        )
    elif estado == 'desactivados':
        usuarios = usuarios.filter(is_active=False).exclude(
            tipo_baja=Usuario.TiposBaja.SUSPENSION
        )
    elif estado == 'inactivos':
        usuarios = usuarios.filter(is_active=False)
    elif estado == 'pendientes':
        usuarios = usuarios.filter(password_temporal=True, is_active=True)
    elif estado == 'solicitudes':
        usuarios = usuarios.filter(activacion_solicitada=True, is_active=True)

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


# -----------------------------------------------------------------------------
# Cuentas en suspensión: suspensión temporal y desactivación definitiva.
def _destino_cuentas(request, estado=None):
    """Vuelve a la pestaña de cuentas desde la que se ejecutó la acción."""
    estado = (
        estado
        or request.POST.get('estado')
        or request.GET.get('estado')
        or 'SUSPENDIDA'
    )
    url = reverse('administrador:cuentas_suspension')
    if estado in ('SUSPENDIDA', 'DESACTIVADA'):
        return f'{url}?estado={estado}'
    return url


def _fecha_reactivacion(request):
    """Lee la fecha opcional de reactivación; informa si el formato es inválido."""
    valor = (request.POST.get('reactivacion_prevista') or '').strip()
    if not valor:
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise servicio_cuentas.CuentaNoGestionable(
            'La fecha de reactivación prevista no es válida.'
        )


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def cuentas_suspension_view(request):
    """Lista las cuentas suspendidas y desactivadas, con búsqueda y paginación."""
    estado = (request.GET.get('estado') or 'SUSPENDIDA').upper()
    if estado not in ('SUSPENDIDA', 'DESACTIVADA'):
        estado = 'SUSPENDIDA'
    busqueda = request.GET.get('q', '').strip()
    rol_seleccionado = request.GET.get('rol', '')

    cuentas = Usuario.objects.filter(
        is_active=False, rol__in=ROLES_GESTIONADOS, eliminada_en__isnull=True,
    ).select_related('baja_por', 'perfil_apoderado').prefetch_related(
        'perfil_apoderado__hijos_a_cargo'
    )

    if estado == 'SUSPENDIDA':
        cuentas = cuentas.filter(tipo_baja=Usuario.TiposBaja.SUSPENSION)
    else:
        cuentas = cuentas.exclude(tipo_baja=Usuario.TiposBaja.SUSPENSION)

    if busqueda:
        cuentas = cuentas.filter(
            Q(first_name__icontains=busqueda)
            | Q(last_name__icontains=busqueda)
            | Q(rut__icontains=busqueda)
            | Q(email__icontains=busqueda)
            | Q(username__icontains=busqueda)
            | Q(motivo_baja__icontains=busqueda)
        )

    if rol_seleccionado in ROLES_GESTIONADOS:
        cuentas = cuentas.filter(rol=rol_seleccionado)

    cuentas = cuentas.order_by('-baja_en', 'first_name', 'last_name')

    totales = Usuario.objects.filter(
        is_active=False, rol__in=ROLES_GESTIONADOS, eliminada_en__isnull=True,
    )
    suspendidas = totales.filter(tipo_baja=Usuario.TiposBaja.SUSPENSION).count()
    desactivadas = totales.exclude(tipo_baja=Usuario.TiposBaja.SUSPENSION).count()
    vencidas = totales.filter(
        tipo_baja=Usuario.TiposBaja.SUSPENSION,
        reactivacion_prevista__lt=timezone.localdate(),
    ).count()

    paginador = Paginator(cuentas, 50)
    pagina = paginador.get_page(request.GET.get('page'))
    filtros = {
        'estado': estado,
        'q': busqueda,
        'rol': rol_seleccionado,
    }

    context = {
        'page_obj': pagina,
        'estado_actual': estado,
        'busqueda': busqueda,
        'rol_seleccionado': rol_seleccionado,
        'roles_disponibles': [
            (valor, etiqueta)
            for valor, etiqueta in Usuario.Roles.choices
            if valor in ROLES_GESTIONADOS
        ],
        'filtros_url': urlencode({k: v for k, v in filtros.items() if v}),
        'total_cuentas': cuentas.count(),
        'total_suspendidas': suspendidas,
        'total_desactivadas': desactivadas,
        'total_vencidas': vencidas,
    }
    return render(request, 'administrador/cuentas_suspension.html', context)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def cuenta_suspender_view(request, user_id):
    """Suspende una cuenta con motivo y fecha opcional de reactivación."""
    usuario = get_object_or_404(
        Usuario, pk=user_id, rol__in=ROLES_GESTIONADOS, eliminada_en__isnull=True,
    )
    try:
        servicio_cuentas.suspender(
            usuario,
            request.user,
            motivo=request.POST.get('motivo', ''),
            reactivacion_prevista=_fecha_reactivacion(request),
        )
    except servicio_cuentas.CuentaNoGestionable as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f'Cuenta de {usuario.get_full_name() or usuario.username} suspendida. '
            'El historial se conserva.',
        )
    return redirect(_destino_gestion_usuarios(request))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def cuenta_desactivar_view(request, user_id):
    """Desactiva una cuenta de forma indefinida, sin borrar historial."""
    usuario = get_object_or_404(
        Usuario, pk=user_id, rol__in=ROLES_GESTIONADOS, eliminada_en__isnull=True,
    )
    try:
        servicio_cuentas.desactivar(
            usuario, request.user, motivo=request.POST.get('motivo', ''),
        )
    except servicio_cuentas.CuentaNoGestionable as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f'Cuenta de {usuario.get_full_name() or usuario.username} desactivada. '
            'El historial se conserva.',
        )
    return redirect(_destino_cuentas(request))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def cuenta_reactivar_view(request, user_id):
    """Reactiva una cuenta suspendida o desactivada."""
    usuario = get_object_or_404(
        Usuario, pk=user_id, rol__in=ROLES_GESTIONADOS, eliminada_en__isnull=True,
    )
    try:
        servicio_cuentas.reactivar(usuario, request.user)
    except servicio_cuentas.CuentaNoGestionable as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f'Cuenta de {usuario.get_full_name() or usuario.username} reactivada.',
        )
    return redirect(_destino_cuentas(request))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def cuenta_motivo_view(request, user_id):
    """Actualiza la nota interna de una cuenta dada de baja."""
    usuario = get_object_or_404(
        Usuario, pk=user_id, rol__in=ROLES_GESTIONADOS, eliminada_en__isnull=True,
    )
    try:
        servicio_cuentas.actualizar_motivo(usuario, request.POST.get('motivo', ''))
    except servicio_cuentas.CuentaNoGestionable as error:
        messages.error(request, str(error))
    else:
        messages.success(request, 'Motivo de la baja actualizado.')
    return redirect(_destino_cuentas(request))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def cuenta_eliminar_view(request, user_id):
    """Confirma y ejecuta la eliminación definitiva (anonimización) de una cuenta."""
    usuario = get_object_or_404(
        Usuario,
        pk=user_id,
        rol__in=ROLES_GESTIONADOS,
        eliminada_en__isnull=True,
    )
    puede_eliminar = (
        not usuario.is_active
        and usuario.tipo_baja == Usuario.TiposBaja.DESACTIVACION
    )
    es_admin = usuario.rol == Usuario.Roles.ADMINISTRADOR

    if request.method == 'POST':
        confirmacion = (request.POST.get('confirmacion') or '').strip()
        motivo = (request.POST.get('motivo') or '').strip()
        errores = []
        if confirmacion != usuario.username:
            errores.append(
                'Escribe exactamente el nombre de usuario para confirmar.'
            )
        if es_admin:
            if (request.POST.get('confirmacion_admin') or '').strip() != 'ELIMINAR ADMIN':
                errores.append(
                    'Para eliminar un administrador escribe «ELIMINAR ADMIN».'
                )
            if request.POST.get('acepto_advertencia') != 'on':
                errores.append(
                    'Debes aceptar la advertencia sobre cuentas administradoras.'
                )
        if errores:
            for error in errores:
                messages.error(request, error)
        else:
            try:
                servicio_cuentas.eliminar(usuario, request.user, motivo=motivo)
            except servicio_cuentas.CuentaNoGestionable as error:
                messages.error(request, str(error))
            else:
                messages.success(
                    request,
                    'Cuenta eliminada. El historial se conserva sin datos '
                    'personales y el RUN quedó libre para un nuevo registro.',
                )
                return redirect(_destino_cuentas(request, 'DESACTIVADA'))

    return render(
        request,
        'administrador/cuenta_eliminar_confirmar.html',
        {
            'objetivo': usuario,
            'es_admin': es_admin,
            'puede_eliminar': puede_eliminar,
        },
    )


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def cuentas_accion_masiva_view(request):
    """Reactiva o desactiva las cuentas seleccionadas en la pantalla."""
    accion = request.POST.get('accion', '')
    ids = request.POST.getlist('ids')

    if not ids:
        messages.warning(request, 'Selecciona al menos una cuenta.')
        return redirect(_destino_cuentas(request))

    if accion == 'reactivar':
        aplicadas, omitidas = servicio_cuentas.reactivar_muchos(ids, request.user)
    elif accion == 'desactivar':
        aplicadas, omitidas = servicio_cuentas.desactivar_muchos(
            ids, request.user, motivo=request.POST.get('motivo', ''),
        )
    else:
        messages.error(request, 'Acción no reconocida.')
        return redirect(_destino_cuentas(request))

    if aplicadas:
        messages.success(
            request,
            f'{len(aplicadas)} cuenta(s) actualizada(s) correctamente.',
        )
    if omitidas:
        detalle = '; '.join(
            f'{usuario.get_full_name() or usuario.username}: {motivo}'
            for usuario, motivo in omitidas[:5]
        )
        messages.warning(
            request,
            f'{len(omitidas)} cuenta(s) no se pudieron actualizar. {detalle}',
        )
    return redirect(_destino_cuentas(request))


def _importacion_para_admin(request, token):
    """Solo el administrador que preparó la carga puede confirmarla."""
    return get_object_or_404(
        ImportacionUsuarios, token=token, administrador=request.user
    )


def _importacion_visible_admin(token):
    """Cualquier administrador puede consultar una carga ya aplicada."""
    importacion = get_object_or_404(ImportacionUsuarios, token=token)
    if importacion.estado != ImportacionUsuarios.Estados.APLICADO:
        raise PermissionDenied('La carga todavía no fue aplicada.')
    return importacion


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def plantilla_usuarios_view(request):
    """Descarga la plantilla de carga masiva con validaciones desplegables."""
    respuesta = HttpResponse(
        generar_plantilla().getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    respuesta['Content-Disposition'] = (
        'attachment; filename="plantilla_carga_usuarios_gesparvu.xlsx"'
    )
    return respuesta


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def importar_usuarios_view(request):
    """Sube, valida y deja en revisión una carga masiva (nada se aplica aún)."""
    if request.method == 'POST':
        form = ImportarUsuariosForm(request.POST, request.FILES)
        if form.is_valid():
            archivo = form.cleaned_data['archivo']
            payload, errores = parsear_archivo(archivo)
            if not errores:
                payload, errores = validar_filas(payload)
            if errores:
                return render(request, 'administrador/usuario_importar.html', {
                    'form': ImportarUsuariosForm(),
                    'errores': errores,
                })
            importacion = ImportacionUsuarios.objects.create(
                token=secrets.token_urlsafe(24),
                administrador=request.user,
                archivo_nombre=archivo.name,
                payload=payload,
            )
            conflictos = [
                fila for fila in payload.get('usuarios', [])
                if fila.get('conflicto')
            ]
            return render(request, 'administrador/usuario_importar_preview.html', {
                'importacion': importacion,
                'payload': payload,
                'conflictos': conflictos,
                'total': (
                    len(payload.get('usuarios', []))
                    + len(payload.get('parvulos', []))
                    + len(payload.get('autorizados', []))
                ),
            })
    else:
        form = ImportarUsuariosForm()

    return render(request, 'administrador/usuario_importar.html', {
        'form': form,
        'errores': [],
    })


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def importar_usuarios_confirmar_view(request, token):
    """Aplica la carga revisada en una sola transacción."""
    importacion = _importacion_para_admin(request, token)
    if importacion.estado == ImportacionUsuarios.Estados.APLICADO:
        messages.info(request, 'Esta carga ya fue aplicada; no se duplicaron registros.')
        return redirect('administrador:importar_resultado', token=importacion.token)

    importacion.resultado = aplicar_importacion(
        importacion,
        request.user,
        reutilizar_filas=request.POST.getlist('reutilizar'),
    )
    importacion.estado = ImportacionUsuarios.Estados.APLICADO
    importacion.save(update_fields=['resultado', 'estado'])
    messages.success(request, 'Carga masiva aplicada correctamente.')
    return redirect('administrador:importar_resultado', token=importacion.token)


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def importar_usuarios_resultado_view(request, token):
    """Muestra el resultado de una carga ya aplicada (visible para todo admin)."""
    importacion = _importacion_visible_admin(token)
    if importacion.estado != ImportacionUsuarios.Estados.APLICADO:
        raise PermissionDenied('La carga todavía no fue aplicada.')
    return render(request, 'administrador/usuario_importar_resultado.html', {
        'importacion': importacion,
        'resultado': importacion.resultado or {},
    })


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def importar_usuarios_descargar_view(request, token):
    """Entrega el Excel de resultado con las contraseñas generadas."""
    importacion = _importacion_visible_admin(token)
    if importacion.estado != ImportacionUsuarios.Estados.APLICADO:
        raise PermissionDenied('La carga todavía no fue aplicada.')
    respuesta = HttpResponse(
        generar_resultado(importacion.resultado or {}).getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    respuesta['Content-Disposition'] = (
        f'attachment; filename="resultado_importacion_{importacion.pk}.xlsx"'
    )
    return respuesta


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def importar_historial_view(request):
    """Lista cargas masivas aplicadas para consultar resultados y claves temporales."""
    importaciones = (
        ImportacionUsuarios.objects.filter(
            estado=ImportacionUsuarios.Estados.APLICADO,
        )
        .select_related('administrador')
        .order_by('-creado')
    )
    return render(request, 'administrador/usuario_importar_historial.html', {
        'importaciones': importaciones,
    })


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def importar_historial_detalle_view(request, token):
    """Muestra el detalle de una carga aplicada (incluye claves temporales)."""
    importacion = _importacion_visible_admin(token)
    if importacion.estado != ImportacionUsuarios.Estados.APLICADO:
        raise PermissionDenied('La carga todavía no fue aplicada.')
    return render(request, 'administrador/usuario_importar_historial_detalle.html', {
        'importacion': importacion,
        'resultado': importacion.resultado or {},
    })


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
def usuario_crear_view(request):
    """Crea una cuenta de apoderado, docente o recepción."""
    if request.method == 'POST':
        form = UsuarioAdminCreateForm(request.POST, request.FILES)
        if form.is_valid():
            usuario = form.save()
            perfil = getattr(usuario, 'perfil_apoderado', None)
            if perfil is not None:
                notificar_cuenta_creada(
                    perfil, actor=request.user, foto_pendiente=not perfil.foto
                )
            for parvulo, anterior in form.reemplazos:
                if anterior is not None:
                    notificar_cambio_titular(
                        parvulo, anterior, actor=request.user, nuevo=False
                    )
                notificar_cambio_titular(
                    parvulo, perfil, actor=request.user, nuevo=True
                )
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
        eliminada_en__isnull=True,
    )

    if request.method == 'POST':
        perfil = getattr(usuario, 'perfil_apoderado', None)
        form = UsuarioAdminUpdateForm(request.POST, request.FILES, instance=usuario)
        if form.is_valid():
            cambios = [
                campo for campo in form.changed_data
                if campo not in ('password1', 'password2', 'parvulos_a_cargo')
            ]
            usuario = form.save()
            perfil = getattr(usuario, 'perfil_apoderado', None)
            if perfil is not None:
                if cambios:
                    notificar_perfil_actualizado(perfil, actor=request.user)
                for parvulo, anterior in form.reemplazos:
                    if anterior is not None:
                        notificar_cambio_titular(
                            parvulo, anterior, actor=request.user, nuevo=False
                        )
                    notificar_cambio_titular(
                        parvulo, perfil, actor=request.user, nuevo=True
                    )
            messages.success(
                request,
                f'Usuario {usuario.get_full_name()} actualizado correctamente.',
            )
            return redirect(_destino_gestion_usuarios(request))
        if form.errors:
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
        eliminada_en__isnull=True,
    )
    try:
        servicio_cuentas.desactivar(usuario, request.user)
    except servicio_cuentas.CuentaNoGestionable as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f'Usuario {usuario.get_full_name()} desactivado. Su historial se conserva.',
        )
    return redirect(_destino_gestion_usuarios(request))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def usuario_activar_view(request, user_id):
    """Reactiva una cuenta previamente desactivada o suspendida."""
    usuario = get_object_or_404(
        Usuario,
        pk=user_id,
        rol__in=ROLES_GESTIONADOS,
        eliminada_en__isnull=True,
    )
    try:
        servicio_cuentas.reactivar(usuario, request.user)
    except servicio_cuentas.CuentaNoGestionable as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f'Usuario {usuario.get_full_name()} reactivado correctamente.',
        )
    return redirect(_destino_gestion_usuarios(request))


@rol_requerido(Usuario.Roles.ADMINISTRADOR)
@require_POST
def usuario_confirmar_view(request, user_id):
    """Confirma manualmente una cuenta sin correo, dejando rastro en auditoría."""
    usuario = get_object_or_404(
        Usuario,
        pk=user_id,
        rol__in=ROLES_GESTIONADOS,
        eliminada_en__isnull=True,
    )
    usuario.ultima_confirmacion = _ancla_confirmacion(usuario)
    usuario.save(update_fields=['ultima_confirmacion'])
    EventoAuditoria.objects.create(
        usuario=request.user,
        accion=EventoAuditoria.Acciones.CUENTA_CONFIRMADA,
        detalle=(
            'Confirmación manual por administrador (sin correo) · '
            f'cuenta: {usuario.get_full_name() or usuario.username} ({usuario.rut})'
        ),
    )
    messages.success(
        request,
        f'Cuenta de {usuario.get_full_name() or usuario.username} confirmada manualmente.',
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
        titular_anterior = parvulo.apoderado_titular
        form = ParvuloAdminForm(request.POST, request.FILES, instance=parvulo)
        if form.is_valid():
            cambios = list(form.changed_data)
            parvulo = form.save()
            if cambios:
                notificar_ficha_actualizada(
                    parvulo, parvulo.apoderado_titular, actor=request.user
                )
                if titular_anterior != parvulo.apoderado_titular:
                    if titular_anterior is not None:
                        notificar_cambio_titular(
                            parvulo, titular_anterior, actor=request.user, nuevo=False
                        )
                    if parvulo.apoderado_titular is not None:
                        notificar_cambio_titular(
                            parvulo, parvulo.apoderado_titular,
                            actor=request.user, nuevo=True,
                        )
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
            notificar_revocacion_autorizado(
                parvulo,
                parvulo.apoderado_titular,
                autorizacion.apoderado,
                actor=request.user,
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