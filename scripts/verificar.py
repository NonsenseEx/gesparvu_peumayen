"""Compila todas las plantillas del proyecto para detectar errores de sintaxis."""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'guarderiaV1.settings')

import django  # noqa: E402
from django.template.loader import get_template  # noqa: E402


def main():
    """Carga Django y compila cada template .html; devuelve el código de salida."""
    django.setup()
    directorio = BASE_DIR / 'templates'
    plantillas = sorted(directorio.rglob('*.html'))
    errores = []

    for archivo in plantillas:
        nombre = archivo.relative_to(directorio).as_posix()
        try:
            get_template(nombre)
        except Exception as exc:  # noqa: BLE001 - queremos listar todos los fallos
            errores.append(f'{nombre}: {exc}')

    print(f'Templates OK ({len(plantillas)} compilados).')
    for error in errores:
        print(f'ERROR {error}', file=sys.stderr)
    return 1 if errores else 0


if __name__ == '__main__':
    sys.exit(main())
