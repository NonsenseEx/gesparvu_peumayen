from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from notificaciones import views as chat_views

from . import emergencia_views, views
from .forms import PasswordResetRequestForm, PasswordResetSetForm

app_name = 'administrador'

urlpatterns = [
    path('', views.landing_view, name='landing'),
    path('login/', views.login_view, name='login'),
    path('login/2fa/', views.verificar_2fa_view, name='verificar_2fa'),
    path('cuenta/activar/', views.activar_cuenta_view, name='activar_cuenta'),
    path('cuenta/confirmar/', views.confirmar_cuenta_view, name='confirmar_cuenta'),
    path(
        'cuenta/confirmar/<uidb64>/<token>/',
        views.confirmar_cuenta_view,
        name='confirmar_cuenta_token',
    ),
    path('seguridad/2fa/', views.seguridad_2fa_view, name='seguridad_2fa'),
    path('registro/', views.registro_view, name='registro'),

    # Recuperación de contraseña
    path(
        'password-reset/',
        views.PasswordResetRequestView.as_view(
            template_name='administrador/password_reset_form.html',
            email_template_name='administrador/password_reset_email.html',
            subject_template_name='administrador/password_reset_subject.txt',
            form_class=PasswordResetRequestForm,
            success_url=reverse_lazy('administrador:password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'password-reset/enviado/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='administrador/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'password-reset/<uidb64>/<token>/',
        views.PasswordResetConfirmView.as_view(
            template_name='administrador/password_reset_confirm.html',
            form_class=PasswordResetSetForm,
            success_url=reverse_lazy('administrador:password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'password-reset/completado/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='administrador/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('mi-perfil/', views.mi_perfil_view, name='mi_perfil'),
    path('auditoria/', views.auditoria_view, name='auditoria'),
    path('periodos/', views.periodos_view, name='periodos'),
    path('periodos/<int:periodo_id>/activar/', views.periodo_activar_view, name='periodo_activar'),
    path('promocion/', views.promocion_view, name='promocion'),
    path('chat/', chat_views.inbox_view, name='chat'),
    path('chat/estado/', chat_views.chat_estado_view, name='chat_estado'),
    path('chat/aviso-global/', chat_views.aviso_global_view, name='aviso_global'),

    # Emergencias y bloqueo de asistencia
    path('emergencia/', emergencia_views.emergencia_panel_view, name='emergencia'),
    path(
        'emergencia/declarar/',
        emergencia_views.declarar_emergencia_view,
        name='emergencia_declarar',
    ),
    path(
        'emergencia/<int:emergencia_id>/finalizar/',
        emergencia_views.finalizar_emergencia_view,
        name='emergencia_finalizar',
    ),
    path(
        'emergencia/bloquear/',
        emergencia_views.bloquear_asistencia_view,
        name='emergencia_bloquear',
    ),
    path(
        'emergencia/desbloquear/',
        emergencia_views.desbloquear_asistencia_view,
        name='emergencia_desbloquear',
    ),
    path(
        'emergencia/contacto/guardar/',
        emergencia_views.contacto_directorio_guardar_view,
        name='emergencia_contacto_guardar',
    ),
    path(
        'emergencia/contacto/<int:contacto_id>/estado/',
        emergencia_views.contacto_directorio_estado_view,
        name='emergencia_contacto_estado',
    ),
    path(
        'emergencia/parvulos/<int:parvulo_id>/contacto/',
        emergencia_views.contacto_parvulo_editar_view,
        name='emergencia_contacto_parvulo',
    ),
    path(
        'emergencia/comunicado/',
        emergencia_views.preparar_comunicado_view,
        name='emergencia_comunicado',
    ),
    path(
        'emergencia/comunicacion/<int:comunicacion_id>/estado/',
        emergencia_views.comunicacion_estado_view,
        name='emergencia_comunicacion_estado',
    ),
    path('docentes/', views.docentes_lista_view, name='docentes'),
    path('apoderados/', views.apoderados_lista_view, name='apoderados'),
    path('usuarios/', views.usuarios_lista_view, name='usuarios'),
    path(
        'cuentas/suspension/',
        views.cuentas_suspension_view,
        name='cuentas_suspension',
    ),
    path(
        'cuentas/suspension/accion/',
        views.cuentas_accion_masiva_view,
        name='cuentas_accion_masiva',
    ),
    path(
        'usuarios/<int:user_id>/suspender/',
        views.cuenta_suspender_view,
        name='cuenta_suspender',
    ),
    path(
        'usuarios/<int:user_id>/desactivar-cuenta/',
        views.cuenta_desactivar_view,
        name='cuenta_desactivar',
    ),
    path(
        'usuarios/<int:user_id>/reactivar/',
        views.cuenta_reactivar_view,
        name='cuenta_reactivar',
    ),
    path(
        'usuarios/<int:user_id>/motivo/',
        views.cuenta_motivo_view,
        name='cuenta_motivo',
    ),
    path(
        'usuarios/<int:user_id>/eliminar/',
        views.cuenta_eliminar_view,
        name='cuenta_eliminar',
    ),
    path('usuarios/plantilla/', views.plantilla_usuarios_view, name='plantilla_usuarios'),
    path('usuarios/importar/', views.importar_usuarios_view, name='importar_usuarios'),
    path(
        'usuarios/importar/<str:token>/confirmar/',
        views.importar_usuarios_confirmar_view,
        name='importar_usuarios_confirmar',
    ),
    path(
        'usuarios/importar/<str:token>/resultado/',
        views.importar_usuarios_resultado_view,
        name='importar_resultado',
    ),
    path(
        'usuarios/importar/<str:token>/descargar/',
        views.importar_usuarios_descargar_view,
        name='importar_descargar',
    ),
    path(
        'usuarios/importar/historial/',
        views.importar_historial_view,
        name='importar_historial',
    ),
    path(
        'usuarios/importar/historial/<str:token>/',
        views.importar_historial_detalle_view,
        name='importar_historial_detalle',
    ),
    path('usuarios/nuevo/', views.usuario_crear_view, name='usuario_crear'),
    path('usuarios/<int:user_id>/editar/', views.usuario_editar_view, name='usuario_editar'),
    path('usuarios/<int:user_id>/desactivar/', views.usuario_desactivar_view, name='usuario_desactivar'),
    path('usuarios/<int:user_id>/activar/', views.usuario_activar_view, name='usuario_activar'),
    path(
        'usuarios/<int:user_id>/confirmar/',
        views.usuario_confirmar_view,
        name='usuario_confirmar',
    ),
    path('parvulos/', views.parvulos_lista_view, name='parvulos'),
    path('parvulos/nuevo/', views.parvulo_crear_view, name='parvulo_crear'),
    path('parvulos/<int:parvulo_id>/editar/', views.parvulo_editar_view, name='parvulo_editar'),
    path(
        'parvulos/<int:parvulo_id>/autorizados/',
        views.autorizados_admin_view,
        name='autorizados_parvulo',
    ),
    path('logout/', views.logout_view, name='logout'),
]