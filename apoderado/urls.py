"""Rutas del portal del apoderado."""
from django.urls import path
from . import views

app_name = 'apoderado'

urlpatterns = [
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('qr/', views.generar_qr_view, name='generar_qr'),
    path('ficha/<int:parvulo_id>/', views.ficha_parvulo_view, name='ficha_parvulo'),
    path('ficha/<int:parvulo_id>/editar/', views.editar_parvulo_view, name='editar_parvulo'),
    path(
        'informacion-importante/',
        views.informacion_importante_view,
        name='informacion_importante',
    ),
    path(
        'informacion-importante/<int:parvulo_id>/',
        views.informacion_importante_view,
        name='informacion_importante_parvulo',
    ),
    path('autorizados/', views.autorizados_view, name='autorizados'),
    path(
        'autorizados/<int:parvulo_id>/',
        views.autorizados_view,
        name='autorizados_parvulo',
    ),
    path('historial-retiros/', views.historial_retiros_view, name='historial_retiros'),
    path('notificaciones/', views.notificaciones_view, name='notificaciones'),
    path('avisos/nuevos/', views.avisos_nuevos_view, name='avisos_nuevos'),
    path(
        'avisos/<int:aviso_id>/leido/',
        views.marcar_aviso_leido_view,
        name='aviso_marcar_leido',
    ),
    path(
        'anotaciones/<int:observacion_id>/acusar/',
        views.acusar_observacion_view,
        name='acusar_observacion',
    ),
]
