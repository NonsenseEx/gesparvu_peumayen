from django.urls import path

from notificaciones import views as chat_views

from . import views

app_name = 'docente'

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('chat/', chat_views.chat_privado_view, name='chat'),
    path('perfil/', views.perfil_view, name='perfil'),
    path('mi-sala/', views.mi_sala_view, name='mi_sala'),
    path('asistencia-sala/', views.asistencia_sala_view, name='asistencia_sala'),
    path('registrar-actividad/', views.registrar_actividad_view, name='registrar_actividad'),
    path(
        'parvulo/<int:parvulo_id>/ficha/',
        views.ficha_parvulo_view,
        name='ficha_parvulo',
    ),
    path(
        'parvulo/<int:parvulo_id>/observacion/',
        views.registrar_observacion_view,
        name='registrar_observacion',
    ),
]
