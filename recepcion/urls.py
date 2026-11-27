from django.urls import path

from notificaciones import views as chat_views

from . import views

app_name = 'recepcion'

urlpatterns = [
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('asistencia/', views.registro_asistencia_view, name='registro_asistencia'),
    path('lista-retiros/', views.lista_retiros_view, name='lista_retiros'),
    path(
        'retiros/<int:retiro_id>/comprobante/',
        views.comprobante_retiro_view,
        name='comprobante_retiro',
    ),
    path('chat/', chat_views.chat_privado_view, name='chat'),
    path('validar-qr/', views.validar_qr_view, name='validar_qr'),
    path('confirmar-retiro/', views.confirmar_retiro_view, name='confirmar_retiro'),
]
