"""Normaliza roles y el estado de titular de los apoderados existentes.

- Cualquier superusuario pasa a rol ADMIN: en la app el rol es la única fuente
  de permisos y el superusuario queda reservado para /admin/ técnico.
- Un usuario con perfil de apoderado no puede tener otro rol (salvo ADMIN).
- `Apoderado.es_titular` se deriva de los párvulos que realmente tiene a cargo.
"""
from django.db import migrations


def normalizar(apps, schema_editor):
    Usuario = apps.get_model('administrador', 'Usuario')
    Apoderado = apps.get_model('apoderado', 'Apoderado')
    Parvulo = apps.get_model('docente', 'Parvulo')

    Usuario.objects.filter(is_superuser=True).update(rol='ADMIN')

    perfiles = Apoderado.objects.filter(usuario__isnull=False)
    for perfil in perfiles.select_related('usuario'):
        usuario = perfil.usuario
        if usuario.rol != 'ADMIN' and usuario.rol != 'APODERADO':
            Usuario.objects.filter(pk=usuario.pk).update(rol='APODERADO')

    con_hijos = set(
        Parvulo.objects.values_list('apoderado_titular_id', flat=True)
    )
    for perfil in Apoderado.objects.all():
        titular = perfil.pk in con_hijos
        if perfil.es_titular != titular:
            Apoderado.objects.filter(pk=perfil.pk).update(es_titular=titular)


def revertir(apps, schema_editor):
    """No se revierte: los roles normalizados son la regla vigente."""


class Migration(migrations.Migration):

    dependencies = [
        ('administrador', '0013_usuario_activacion_solicitada_and_more'),
        ('apoderado', '0007_apoderado_foto_pendiente_alter_apoderado_es_titular'),
        ('docente', '0013_alter_parvulo_terceros_autorizados'),
    ]

    operations = [
        migrations.RunPython(normalizar, revertir),
    ]
