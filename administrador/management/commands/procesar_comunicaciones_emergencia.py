"""Procesa la cola de comunicaciones de emergencia con el proveedor configurado.

Hoy el proveedor por defecto es manual: el comando informa cuántas
comunicaciones están pendientes y no intenta enviarlas. Cuando se configure un
proveedor externo, este comando será el punto de envío sin cambiar la interfaz.
"""
from django.core.management.base import BaseCommand
from django.utils import timezone

from administrador.models import ComunicacionEmergencia
from administrador.services.proveedores_emergencia import obtener_proveedor


class Command(BaseCommand):
    help = 'Procesa las comunicaciones de emergencia pendientes.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--limite',
            type=int,
            default=50,
            help='Máximo de comunicaciones a procesar (por defecto 50).',
        )

    def handle(self, *args, **options):
        limite = max(1, options['limite'])
        proveedor = obtener_proveedor()
        pendientes = list(
            ComunicacionEmergencia.objects.filter(
                estado=ComunicacionEmergencia.Estados.PENDIENTE
            ).order_by('creado')[:limite]
        )

        if not pendientes:
            self.stdout.write('No hay comunicaciones pendientes.')
            return

        if proveedor.nombre == 'manual':
            self.stdout.write(
                f'Hay {len(pendientes)} comunicación(es) pendiente(s). '
                'El proveedor está en modo manual: gestiónalas desde el panel '
                'de emergencia (llamada, WhatsApp o copia del mensaje).'
            )
            return

        enviadas = 0
        fallidas = 0
        for comunicacion in pendientes:
            exito, referencia, error = proveedor.enviar(comunicacion)
            if exito:
                comunicacion.estado = ComunicacionEmergencia.Estados.ENVIADO
                comunicacion.proveedor = proveedor.nombre
                comunicacion.referencia_externa = referencia or ''
                comunicacion.enviado_en = timezone.now()
                comunicacion.error = ''
                enviadas += 1
            else:
                comunicacion.estado = ComunicacionEmergencia.Estados.FALLIDO
                comunicacion.proveedor = proveedor.nombre
                comunicacion.error = error or 'Error desconocido'
                fallidas += 1
            comunicacion.save(
                update_fields=[
                    'estado',
                    'proveedor',
                    'referencia_externa',
                    'enviado_en',
                    'error',
                ]
            )

        self.stdout.write(
            self.style.SUCCESS(
                f'Comunicaciones procesadas: {enviadas} enviadas, {fallidas} fallidas.'
            )
        )
