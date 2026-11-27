from django.core.management.base import BaseCommand

from notificaciones.servicios import limpiar_mensajes_viejos


class Command(BaseCommand):
    """Elimina los mensajes de jornadas anteriores (borrado diario del chat)."""

    help = 'Borra los mensajes de la mensajería interna de días anteriores.'

    def handle(self, *args, **options):
        eliminados = limpiar_mensajes_viejos()
        self.stdout.write(
            self.style.SUCCESS(f'Mensajes anteriores a hoy eliminados: {eliminados}.')
        )
