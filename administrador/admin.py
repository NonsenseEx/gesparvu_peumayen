"""Registro en el admin de Django de los modelos de control del sistema."""
from django.contrib import admin, messages

from .models import EventoAuditoria, PeriodoEscolar
from .periodos import activar_periodo


@admin.register(PeriodoEscolar)
class PeriodoEscolarAdmin(admin.ModelAdmin):
    """Admin de períodos escolares: permite fijar cuál está activo."""

    list_display = ('anio', 'semestre', 'fecha_inicio', 'fecha_fin', 'activo')
    list_filter = ('activo', 'anio', 'semestre')
    ordering = ('-anio', '-semestre')
    actions = ['activar_periodos']

    @admin.action(description='Activar el período seleccionado (desactiva los demás)')
    def activar_periodos(self, request, queryset):
        """Fija un solo período activo, que será usado por los nuevos registros."""
        if queryset.count() != 1:
            self.message_user(
                request, 'Selecciona exactamente un período.', messages.ERROR
            )
            return
        periodo = activar_periodo(queryset.first())
        self.message_user(
            request, f'Período {periodo.etiqueta} activado.', messages.SUCCESS
        )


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
