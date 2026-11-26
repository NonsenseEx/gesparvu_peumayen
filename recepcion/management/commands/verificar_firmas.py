"""Comando de integridad: comprueba el hash SHA-256 de todas las firmas de retiro."""
from django.core.management.base import BaseCommand

from recepcion.models import Retiro


class Command(BaseCommand):
    """Verifica que cada archivo de firma coincida con su hash almacenado."""

    help = 'Verifica la integridad de las firmas digitales de los retiros.'

    def handle(self, *args, **options):
        """Recorre los retiros e informa cuántas firmas son válidas o no."""
        retiros = Retiro.objects.exclude(firma_digital='').exclude(hash_firma__isnull=True)
        validas = 0
        invalidas = []

        for retiro in retiros:
            if retiro.verificar_integridad_firma():
                validas += 1
            else:
                invalidas.append(retiro.pk)

        self.stdout.write(f'Firmas verificadas correctamente: {validas}')
        if invalidas:
            self.stdout.write(
                self.style.ERROR(
                    f'Firmas con hash inconsistente ({len(invalidas)}): {invalidas}'
                )
            )
        else:
            self.stdout.write(self.style.SUCCESS('Todas las firmas son íntegras.'))
