from django.urls import path

from . import views

app_name = 'reportes'

urlpatterns = [
    path('', views.reportes_view, name='reportes'),
    path('exportar-excel/', views.exportar_excel_view, name='exportar_excel'),
    path(
        'parvulos/<int:parvulo_id>/imprimir/',
        views.parvulo_imprimir_view,
        name='parvulo_imprimir',
    ),
]
