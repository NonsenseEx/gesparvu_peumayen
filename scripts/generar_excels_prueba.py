"""Genera los Excel de prueba de la importación masiva de GESPARVU.

Uso:
    python scripts/generar_excels_prueba.py [carpeta_salida]

Por defecto escribe en `excel_pruebas/` (ignorada por git). Los archivos usan
RUN ficticios con dígito verificador válido, por lo que pasan la validación
chilena sin contener datos personales reales.
"""
from datetime import date, timedelta
from pathlib import Path
import sys

from openpyxl import Workbook


# Deben coincidir con administrador/services/importacion_usuarios.py.
USUARIOS_HEADERS = (
    'RUN', 'Nombres', 'Apellidos', 'Email', 'Teléfono',
    'Rol', 'Nivel sala', 'Sala',
)
USUARIOS_HEADERS_ESTADOS = USUARIOS_HEADERS + ('Estado', 'Motivo de baja')
USUARIOS_HEADERS_COMPLETOS = USUARIOS_HEADERS_ESTADOS + ('Clave temporal',)
PARVULOS_HEADERS = (
    'RUN', 'Nombres', 'Apellidos', 'Fecha nacimiento', 'Nivel sala', 'Sala',
    'RUN apoderado titular', 'Detalles médicos',
    'Contacto emergencia nombre', 'Contacto emergencia teléfono',
    'Contacto emergencia parentesco',
)
AUTORIZADOS_HEADERS = ('RUN párvulo', 'RUN autorizado', 'Vigente hasta')


def _dv(cuerpo):
    """Dígito verificador módulo 11."""
    suma, multiplo = 0, 2
    for caracter in reversed(str(cuerpo)):
        suma += int(caracter) * multiplo
        multiplo = 2 if multiplo == 7 else multiplo + 1
    resto = 11 - (suma % 11)
    if resto == 11:
        return '0'
    if resto == 10:
        return 'K'
    return str(resto)


def rut(cuerpo):
    """Devuelve el RUN completo con guion y DV válido."""
    return f'{cuerpo}-{_dv(cuerpo)}'


def _libro(usuarios=(), parvulos=(), autorizados=(),
           usuarios_headers=USUARIOS_HEADERS):
    libro = Workbook()
    libro.remove(libro.active)

    hoja = libro.create_sheet('Usuarios')
    hoja.append(usuarios_headers)
    for fila in usuarios:
        hoja.append(fila)

    hoja = libro.create_sheet('Párvulos')
    hoja.append(PARVULOS_HEADERS)
    for fila in parvulos:
        hoja.append(fila)

    hoja = libro.create_sheet('Autorizados')
    hoja.append(AUTORIZADOS_HEADERS)
    for fila in autorizados:
        hoja.append(fila)

    return libro


def _guardar(libro, carpeta, nombre):
    ruta = carpeta / nombre
    libro.save(ruta)
    print(f'  {nombre}')
    return ruta


def _caso_base():
    """Datos del camino feliz, reutilizados por la prueba de reimportación."""
    admin = rut('85000001')
    recepcion = rut('85000002')
    docente_medio = rut('85000003')
    docente_cuna = rut('85000004')
    titular = rut('85000010')
    autorizado = rut('85000011')
    hijo_medio = rut('85000020')
    hijo_cuna = rut('85000021')

    usuarios = [
        [admin, 'María', 'Admin', 'admin@ejemplo.cl', '+56911111111', 'ADMIN', '', ''],
        [recepcion, 'Carlos', 'Recepción', 'recepcion@ejemplo.cl', '+56922222222', 'RECEPCION', '', ''],
        [docente_medio, 'Daniela', 'Docente', '', '+56933333333', 'DOCENTE', 'NIVEL_MEDIO', '3'],
        [docente_cuna, 'Diego', 'Docente', '', '+56944444444', 'DOCENTE', 'SALA_CUNA', '1'],
        [titular, 'Ana', 'Titular', 'ana@ejemplo.cl', '+56955555555', 'APODERADO', '', ''],
        [autorizado, 'Luis', 'Autorizado', 'luis@ejemplo.cl', '+56966666666', 'APODERADO', '', ''],
    ]
    parvulos = [
        [
            hijo_medio, 'Marta', 'Titular', date(2021, 5, 1), 'NIVEL_MEDIO', '3',
            titular, 'Sin alergias', 'Ana', '+56955555555', 'Madre',
        ],
        [
            hijo_cuna, 'Pedro', 'Titular', date(2023, 8, 15), 'SALA_CUNA', '1',
            titular, '', 'Ana', '+56955555555', 'Madre',
        ],
    ]
    autorizados = [
        [hijo_medio, autorizado, date.today() + timedelta(days=300)],
        [hijo_cuna, autorizado, ''],
    ]
    return usuarios, parvulos, autorizados


def generar(carpeta):
    carpeta.mkdir(parents=True, exist_ok=True)
    print(f'Generando Excel de prueba en {carpeta}')

    # 1) Camino feliz.
    usuarios, parvulos, autorizados = _caso_base()
    _guardar(_libro(usuarios, parvulos, autorizados), carpeta, 'equipo_prueba_v2.xlsx')

    # 2) Reimportación: mismo contenido que el caso base.
    _guardar(_libro(usuarios, parvulos, autorizados), carpeta, 'equipo_reimportacion.xlsx')

    # 3) Errores de validación variados.
    usuarios_error = [
        ['12345678-0', 'RUN', 'Inválido', '', '', 'DOCENTE', 'NIVEL_MEDIO', '3'],
        [rut('85000030'), '', '', '', '', 'RECEPCION', '', ''],
        [rut('85000031'), 'Rol', 'Inválido', '', '', 'PROFESOR', '', ''],
        [rut('85000032'), 'Nivel', 'Inválido', '', '', 'DOCENTE', 'PREKINDER', '3'],
        [rut('85000033'), 'Sala', 'Inválida', '', '', 'DOCENTE', 'NIVEL_MEDIO', '99'],
        [rut('85000034'), 'Duplicado', 'Uno', '', '', 'RECEPCION', '', ''],
        [rut('85000034'), 'Duplicado', 'Dos', '', '', 'RECEPCION', '', ''],
    ]
    parvulos_error = [
        [
            rut('85000040'), 'Futuro', 'Nacimiento', date.today() + timedelta(days=30),
            'NIVEL_MEDIO', '3', rut('85000010'), '', '', '', '',
        ],
        [
            rut('85000041'), 'Fecha', 'Inválida', '31/02/2020',
            'NIVEL_MEDIO', '3', rut('85000010'), '', '', '', '',
        ],
        [
            rut('85000042'), 'Titular', 'Inexistente', date(2020, 1, 1),
            'NIVEL_MEDIO', '3', rut('85999999'), '', '', '', '',
        ],
    ]
    _guardar(_libro(usuarios_error, parvulos_error, []), carpeta, 'equipo_errores_validacion.xlsx')

    # 4) Autorizaciones inválidas: fechas, duplicados y exceso de autorizados.
    titular = rut('85000010')
    hijo = rut('85000020')
    autorizados_extra = [rut(f'8500004{i}') for i in range(1, 5)]
    usuarios_auth = [
        [titular, 'Ana', 'Titular', '', '+56955555555', 'APODERADO', '', ''],
        *[
            [run, f'Autorizado {indice}', 'Prueba', '', '', 'APODERADO', '', '']
            for indice, run in enumerate(autorizados_extra, start=1)
        ],
    ]
    parvulos_auth = [[
        hijo, 'Marta', 'Titular', date(2021, 5, 1), 'NIVEL_MEDIO', '3',
        titular, '', '', '', '',
    ]]
    autorizados_auth = [
        [hijo, autorizados_extra[0], date.today() - timedelta(days=1)],   # pasada
        [hijo, autorizados_extra[1], date.today() + timedelta(days=400)],  # > 1 año
        [hijo, autorizados_extra[2], 'no-es-fecha'],                       # inválida
        [hijo, autorizados_extra[3], date.today() + timedelta(days=90)],   # 4ta vigente
        [hijo, autorizados_extra[3], date.today() + timedelta(days=120)],  # par repetido
        [rut('85999998'), autorizados_extra[0], ''],                       # párvulo inexistente
        [hijo, rut('85999997'), ''],                                       # autorizado inexistente
    ]
    _guardar(
        _libro(usuarios_auth, parvulos_auth, autorizados_auth),
        carpeta, 'equipo_autorizaciones_invalidas.xlsx',
    )

    # 5) Fórmulas: deben rechazarse aunque el resto sea válido.
    usuarios, parvulos, autorizados = _caso_base()
    libro = _libro(usuarios, parvulos, autorizados)
    libro['Usuarios']['A2'] = '=1+1'
    _guardar(libro, carpeta, 'equipo_formulas.xlsx')

    # 6) Encabezados incorrectos.
    libro = _libro(*_caso_base())
    libro['Usuarios']['A1'] = 'Rut'
    _guardar(libro, carpeta, 'equipo_encabezados_malos.xlsx')

    # 7) Cuentas con estado opcional (activa, suspendida y desactivada).
    usuarios_estados = [
        [
            rut('87000001'), 'Paula', 'Activa', 'paula@ejemplo.cl', '+56970000001',
            'RECEPCION', '', '', 'ACTIVA', '',
        ],
        [
            rut('87000002'), 'Sofía', 'Suspendida', 'sofia@ejemplo.cl', '+56970000002',
            'DOCENTE', 'NIVEL_MEDIO', '3', 'SUSPENDIDA',
            'Licencia médica hasta fin de semestre',
        ],
        [
            rut('87000003'), 'Andrés', 'Desactivado', 'andres@ejemplo.cl', '+56970000003',
            'APODERADO', '', '', 'DESACTIVADA', 'Retiro voluntario del establecimiento',
        ],
    ]
    _guardar(
        _libro(usuarios_estados, usuarios_headers=USUARIOS_HEADERS_ESTADOS),
        carpeta, 'equipo_estados_cuenta.xlsx',
    )

    # 8) Límites por hoja (500 válidas / 501 rechazadas).
    for cantidad, nombre in ((500, 'equipo_limite_500.xlsx'), (501, 'equipo_limite_501.xlsx')):
        filas = [
            [rut(f'86{indice:06d}'), f'Usuario {indice}', 'Prueba', '', '', 'RECEPCION', '', '']
            for indice in range(cantidad)
        ]
        _guardar(_libro(filas), carpeta, nombre)

    print('Listo.')


def main():
    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('excel_pruebas')
    generar(destino)


if __name__ == '__main__':
    main()
