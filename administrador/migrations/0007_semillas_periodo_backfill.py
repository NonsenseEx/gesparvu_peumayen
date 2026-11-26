"""Siembra los períodos 2026/2027 y asocia los registros existentes al activo."""
from datetime import date

from django.db import migrations


PERIODOS = (
    (2026, 1, date(2026, 1, 1), date(2026, 6, 30)),
    (2026, 2, date(2026, 7, 1), date(2026, 12, 31)),
    (2027, 1, date(2027, 1, 1), date(2027, 6, 30)),
    (2027, 2, date(2027, 7, 1), date(2027, 12, 31)),
)
ACTIVO = (2026, 2)

MODELOS_CON_PERIODO = (
    ('administrador', 'EventoAuditoria'),
    ('apoderado', 'AvisoRetiro'),
    ('docente', 'Asistencia'),
    ('docente', 'InformacionImportante'),
    ('docente', 'Novedad'),
    ('docente', 'ObservacionPersonal'),
    ('notificaciones', 'Mensaje'),
    ('recepcion', 'Retiro'),
)


# -----------------------------------------------------------------------------
# Multianualidad: los cuatro períodos se crean siempre; 2026-2 queda activo.
def crear_periodos(apps, schema_editor):
    """Crea 2026-1, 2026-2, 2027-1 y 2027-2; marca 2026-2 como activo."""
    periodo = apps.get_model('administrador', 'PeriodoEscolar')
    for anio, semestre, inicio, fin in PERIODOS:
        periodo.objects.get_or_create(
            anio=anio,
            semestre=semestre,
            defaults={'fecha_inicio': inicio, 'fecha_fin': fin},
        )
    periodo.objects.update(activo=False)
    periodo.objects.filter(anio=ACTIVO[0], semestre=ACTIVO[1]).update(activo=True)


def backfill_periodo(apps, schema_editor):
    """Asocia al período activo todos los registros que no tenían período."""
    periodo = apps.get_model('administrador', 'PeriodoEscolar')
    actual = periodo.objects.filter(activo=True).first()
    if actual is None:
        return
    for app_label, nombre_modelo in MODELOS_CON_PERIODO:
        modelo = apps.get_model(app_label, nombre_modelo)
        modelo.objects.filter(periodo__isnull=True).update(periodo=actual)


class Migration(migrations.Migration):
    """Siembra inicial de períodos escolares y backfill histórico."""

    dependencies = [
        ('administrador', '0006_periodoescolar_eventoauditoria'),
        ('apoderado', '0004_avisoretiro_periodo'),
        ('docente', '0008_asistencia_periodo_informacionimportante_periodo_and_more'),
        ('notificaciones', '0002_mensaje_periodo'),
        ('recepcion', '0002_retiro_periodo'),
    ]

    operations = [
        migrations.RunPython(crear_periodos, migrations.RunPython.noop),
        migrations.RunPython(backfill_periodo, migrations.RunPython.noop),
    ]
