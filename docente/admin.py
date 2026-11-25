from django.contrib import admin

from .models import (
    Asistencia,
    InformacionImportante,
    Novedad,
    ObservacionPersonal,
    Parvulo,
)


@admin.register(Parvulo)
class ParvuloAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'apellido', 'rut', 'sala_nivel', 'sala', 'estado_actual')
    list_filter = ('sala_nivel', 'sala', 'estado_actual')
    search_fields = ('nombre', 'apellido', 'rut')


@admin.register(Asistencia)
class AsistenciaAdmin(admin.ModelAdmin):
    list_display = ('parvulo', 'fecha', 'hora_ingreso', 'estado')
    list_filter = ('fecha', 'estado')
    search_fields = ('parvulo__nombre', 'parvulo__apellido', 'parvulo__rut')


@admin.register(Novedad)
class NovedadAdmin(admin.ModelAdmin):
    list_display = ('parvulo', 'categoria', 'registrado_por', 'fecha_hora')
    list_filter = ('categoria', 'fecha_hora')
    search_fields = ('parvulo__nombre', 'parvulo__apellido', 'observaciones')


@admin.register(ObservacionPersonal)
class ObservacionPersonalAdmin(admin.ModelAdmin):
    list_display = ('parvulo', 'gravedad', 'fecha', 'hora', 'registrado_por')
    list_filter = ('gravedad', 'fecha')
    search_fields = ('parvulo__nombre', 'parvulo__apellido', 'descripcion')


@admin.register(InformacionImportante)
class InformacionImportanteAdmin(admin.ModelAdmin):
    list_display = ('parvulo', 'asunto', 'registrado_por', 'fecha', 'hora')
    list_filter = ('fecha',)
    search_fields = (
        'parvulo__nombre', 'parvulo__apellido', 'asunto', 'descripcion'
    )
