"""Registro de los modelos de apoderados en el admin de Django."""
from django.contrib import admin

from .models import Apoderado, AvisoRetiro, NotificacionApoderado


@admin.register(Apoderado)
class ApoderadoAdmin(admin.ModelAdmin):
    list_display = ('nombres', 'apellidos', 'rut', 'es_titular', 'usuario', 'tiene_foto')
    list_filter = ('es_titular',)
    search_fields = ('nombres', 'apellidos', 'rut', 'usuario__username')

    @admin.display(boolean=True, description='Foto')
    def tiene_foto(self, obj):
        return bool(obj.foto)


@admin.register(AvisoRetiro)
class AvisoRetiroAdmin(admin.ModelAdmin):
    list_display = ('destinatario', 'retiro', 'leido', 'creado')
    list_filter = ('leido', 'creado')
    search_fields = ('destinatario__nombres', 'destinatario__apellidos', 'destinatario__rut')


@admin.register(NotificacionApoderado)
class NotificacionApoderadoAdmin(admin.ModelAdmin):
    """Consulta de solo lectura: la bandeja se escribe solo desde los servicios."""

    list_display = ('creado', 'destinatario', 'tipo', 'titulo', 'leido')
    list_filter = ('tipo', 'leido')
    search_fields = (
        'destinatario__nombres', 'destinatario__apellidos',
        'destinatario__rut', 'titulo',
    )
    date_hierarchy = 'creado'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
