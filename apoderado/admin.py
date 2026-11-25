"""Registro de los modelos de apoderados en el admin de Django."""
from django.contrib import admin

from .models import Apoderado, AvisoRetiro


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
