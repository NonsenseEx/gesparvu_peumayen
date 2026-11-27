from django.contrib import admin

from .models import Mensaje


@admin.register(Mensaje)
class MensajeAdmin(admin.ModelAdmin):
    list_display = ('fecha_hora', 'tipo', 'sala', 'autor', 'destinatario', 'contenido')
    list_filter = ('tipo', 'fecha_hora', 'sala')
    search_fields = (
        'contenido',
        'autor__username',
        'autor__first_name',
        'autor__last_name',
        'destinatario__username',
    )
    readonly_fields = ('fecha_hora',)
