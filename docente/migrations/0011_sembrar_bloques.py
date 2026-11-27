"""Siembra los bloques horarios y los asigna a los registros existentes."""
from django.db import migrations

from docente.bloques import bloque_para_hora, sembrar_bloques


def adelante(apps, schema_editor):
    sembrar_bloques(apps)

    bloques = list(apps.get_model('docente', 'BloqueAsistencia').objects.all())
    if not bloques:
        return

    asistencia_modelo = apps.get_model('docente', 'Asistencia')
    for registro in asistencia_modelo.objects.filter(bloque__isnull=True):
        bloque, _ = bloque_para_hora(registro.hora_ingreso, bloques)
        if bloque is not None:
            asistencia_modelo.objects.filter(pk=registro.pk).update(bloque=bloque)

    lote_modelo = apps.get_model('docente', 'LoteAsistencia')
    for lote in lote_modelo.objects.filter(bloque__isnull=True):
        bloque, _ = bloque_para_hora(
            lote.creado.time() if lote.creado else None, bloques
        )
        if bloque is not None:
            lote_modelo.objects.filter(pk=lote.pk).update(bloque=bloque)


def atras(apps, schema_editor):
    """Los bloques se conservan: quitarlos dejaría registros sin franja."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('docente', '0010_bloques_asistencia'),
    ]

    operations = [
        migrations.RunPython(adelante, atras),
    ]
