# Estados de cuenta: suspensión temporal y desactivación definitiva.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def marcar_inactivas_como_desactivadas(apps, schema_editor):
    """Las cuentas ya inactivas quedan como desactivadas definitivas.

    Antes de este cambio solo existía `is_active`; no había forma de distinguir
    una suspensión temporal de una baja definitiva. Las cuentas inactivas
    existentes se consideran desactivaciones para no reactivarlas por error.
    """
    Usuario = apps.get_model('administrador', 'Usuario')
    Usuario.objects.filter(is_active=False).update(tipo_baja='DESACTIVACION')


def revertir(apps, schema_editor):
    """La información de estado no se pierde al revertir: solo se deja vacía."""
    Usuario = apps.get_model('administrador', 'Usuario')
    Usuario.objects.update(tipo_baja='')


class Migration(migrations.Migration):

    dependencies = [
        ('administrador', '0014_normalizar_roles_y_titulares'),
    ]

    operations = [
        migrations.AddField(
            model_name='usuario',
            name='baja_en',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Fecha de baja'),
        ),
        migrations.AddField(
            model_name='usuario',
            name='baja_por',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='bajas_aplicadas',
                to=settings.AUTH_USER_MODEL,
                verbose_name='Baja aplicada por',
            ),
        ),
        migrations.AddField(
            model_name='usuario',
            name='motivo_baja',
            field=models.TextField(blank=True, verbose_name='Motivo de la baja'),
        ),
        migrations.AddField(
            model_name='usuario',
            name='reactivacion_prevista',
            field=models.DateField(blank=True, null=True, verbose_name='Reactivación prevista'),
        ),
        migrations.AddField(
            model_name='usuario',
            name='tipo_baja',
            field=models.CharField(
                blank=True,
                choices=[
                    ('SUSPENSION', 'Suspensión temporal'),
                    ('DESACTIVACION', 'Desactivación definitiva'),
                ],
                default='',
                max_length=15,
                verbose_name='Tipo de baja',
            ),
        ),
        migrations.RunPython(marcar_inactivas_como_desactivadas, revertir),
    ]
