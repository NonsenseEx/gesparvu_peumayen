"""Registro en el admin de Django de los modelos de control del sistema."""
from django.contrib import admin

from .models import EventoAuditoria, PeriodoEscolar


@admin.register(PeriodoEscolar)
class PeriodoEscolarAdmin(admin.ModelAdmin):
    """Admin de períodos escolares: permite fijar cuál está activo."""

    list_display = ('anio', 'semestre', 'fecha_inicio', 'fecha_fin', 'activo')
    list_filter = ('activo', 'anio', 'semestre')
    ordering = ('-anio', '-semestre')


@admin.register(EventoAuditoria)
class EventoAuditoriaAdmin(admin.ModelAdmin):
    """Bitácora de solo lectura: ningún evento puede editarse desde la interfaz."""

    list_display = ('fecha_hora', 'accion', 'usuario', 'parvulo', 'ip')
    list_filter = ('accion', 'periodo')
    search_fields = ('usuario__username', 'usuario__rut', 'detalle', 'ip')
    date_hierarchy = 'fecha_hora'
    readonly_fields = (
        'usuario', 'accion', 'parvulo', 'detalle', 'ip', 'fecha_hora', 'periodo'
    )

    def has_add_permission(self, request):
        """Los eventos solo los genera el servidor."""
        return False

    def has_change_permission(self, request, obj=None):
        """La bitácora es inmutable."""
        return False
