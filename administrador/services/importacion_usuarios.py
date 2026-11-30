"""Carga masiva de usuarios desde Excel, revisada y aplicada por administración.

La plantilla no incluye contraseñas ni fotos: las contraseñas se generan al
aplicar y se entregan solo en el Excel de resultado. La foto queda pendiente
para que cada apoderado la suba desde su portal.
"""
import secrets
import string
from datetime import date, datetime
from io import BytesIO

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from apoderado.models import Apoderado, AutorizacionRetiro
from apoderado.notificaciones_service import notificar_cuenta_creada
from docente.models import Parvulo

from ..forms import validar_password_estricta
from ..models import Sala, Usuario
from ..validators import formatear_rut, validar_rut_chileno

MAX_FILAS = 500
USUARIOS_HEADERS = (
    'RUN', 'Nombres', 'Apellidos', 'Email', 'Teléfono',
    'Rol', 'Nivel sala', 'Sala', 'Es titular',
)
PARVULOS_HEADERS = (
    'RUN', 'Nombres', 'Apellidos', 'Fecha nacimiento', 'Nivel sala', 'Sala',
    'RUN apoderado titular', 'Detalles médicos',
    'Contacto emergencia nombre', 'Contacto emergencia teléfono',
    'Contacto emergencia parentesco',
)
AUTORIZADOS_HEADERS = ('RUN párvulo', 'RUN autorizado', 'Vigente hasta')

ROLES_IMPORTABLES = (
    Usuario.Roles.ADMINISTRADOR,
    Usuario.Roles.RECEPCION,
    Usuario.Roles.DOCENTE,
    Usuario.Roles.APODERADO,
)


# -----------------------------------------------------------------------------
# Plantilla
def _estilo_encabezado(hoja, columnas):
    relleno = PatternFill('solid', fgColor='1F4E78')
    for numero in range(1, columnas + 1):
        celda = hoja.cell(row=1, column=numero)
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = relleno
        celda.alignment = Alignment(vertical='center', wrap_text=True)
        hoja.column_dimensions[get_column_letter(numero)].width = 22
    hoja.freeze_panes = 'A2'


def generar_plantilla():
    """Devuelve un .xlsx con las tres hojas de datos e instrucciones."""
    libro = Workbook()
    instrucciones = libro.active
    instrucciones.title = 'Instrucciones'
    texto = [
        ('GESPARVU · Carga masiva de usuarios', ''),
        ('', ''),
        ('1', 'Completa las hojas Usuarios, Párvulos y Autorizados (esta última es opcional).'),
        ('2', 'No incluyas contraseñas ni fotos: se generan y avisan al aplicar.'),
        ('3', 'RUN con formato 12345678-9, sin puntos. Máximo 500 filas por hoja.'),
        ('4', 'Nivel sala: SALA_CUNA, NIVEL_MEDIO o TRANSICION. Sala: número 1 a 10.'),
        ('5', 'Fechas: AAAA-MM-DD o DD/MM/AAAA. Vigente hasta puede quedar vacía.'),
        ('6', 'Todos los párvulos necesitan un apoderado titular existente o incluido en Usuarios.'),
        ('7', 'La carga es todo o nada: si hay errores, no se crea ningún registro.'),
    ]
    for fila, (titulo, detalle) in enumerate(texto, start=1):
        instrucciones.cell(row=fila, column=1, value=titulo).font = Font(bold=True)
        instrucciones.cell(row=fila, column=2, value=detalle).alignment = Alignment(wrap_text=True)
    instrucciones.column_dimensions['A'].width = 38
    instrucciones.column_dimensions['B'].width = 95

    usuarios = libro.create_sheet('Usuarios')
    usuarios.append(USUARIOS_HEADERS)
    usuarios.append([
        '95111111-1', 'María', 'González', 'maria@ejemplo.cl', '+56911111111',
        'DOCENTE', 'NIVEL_MEDIO', '3', 'SÍ',
    ])
    usuarios.append([
        '95111112-0', 'Carlos', 'Pérez', 'carlos@ejemplo.cl', '+56922222222',
        'APODERADO', '', '', 'SÍ',
    ])
    _estilo_encabezado(usuarios, len(USUARIOS_HEADERS))
    roles = DataValidation(
        type='list', formula1='"ADMIN,RECEPCION,DOCENTE,APODERADO"', allow_blank=True
    )
    usuarios.add_data_validation(roles)
    roles.add(f'F2:F{MAX_FILAS + 1}')
    niveles = DataValidation(
        type='list', formula1='"SALA_CUNA,NIVEL_MEDIO,TRANSICION"', allow_blank=True
    )
    usuarios.add_data_validation(niveles)
    niveles.add(f'G2:G{MAX_FILAS + 1}')

    parvulos = libro.create_sheet('Párvulos')
    parvulos.append(PARVULOS_HEADERS)
    parvulos.append([
        '95222222-2', 'Luis', 'Pérez', '2020-05-01', 'NIVEL_MEDIO', '3',
        '95111112-0', 'Sin alergias', 'Ana', '+56933333333', 'Madre',
    ])
    _estilo_encabezado(parvulos, len(PARVULOS_HEADERS))

    autorizados = libro.create_sheet('Autorizados')
    autorizados.append(AUTORIZADOS_HEADERS)
    autorizados.append(['95222222-2', '95111113-9', '2026-12-31'])
    _estilo_encabezado(autorizados, len(AUTORIZADOS_HEADERS))

    salida = BytesIO()
    libro.save(salida)
    salida.seek(0)
    return salida


# -----------------------------------------------------------------------------
# Lectura
def _valor(celda):
    valor = celda.value
    if valor is None:
        return ''
    if isinstance(valor, datetime):
        return valor.strftime('%Y-%m-%d')
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor).strip()


def _leer_hoja(libro, nombre, encabezados, errores, obligatoria=True):
    if nombre not in libro.sheetnames:
        if obligatoria:
            errores.append(f'Falta la hoja "{nombre}".')
        return []
    hoja = libro[nombre]
    encontrados = tuple(_valor(celda) for celda in hoja[1][:len(encabezados)])
    if encontrados != encabezados:
        errores.append(
            f'Encabezados de "{nombre}" incorrectos. '
            f'Se esperan: {", ".join(encabezados)}.'
        )
        return []
    filas = []
    for numero, fila in enumerate(hoja.iter_rows(min_row=2), start=2):
        valores = [_valor(celda) for celda in fila[:len(encabezados)]]
        if not any(valores):
            continue
        if any(celda.data_type == 'f' for celda in fila[:len(encabezados)]):
            errores.append(f'{nombre} fila {numero}: no se permiten fórmulas.')
            continue
        registro = dict(zip(encabezados, valores))
        registro['_fila'] = numero
        filas.append(registro)
    if len(filas) > MAX_FILAS:
        errores.append(f'La hoja "{nombre}" supera el máximo de {MAX_FILAS} filas.')
    return filas[:MAX_FILAS]


def parsear_archivo(archivo):
    """Lee el .xlsx y devuelve (payload, errores) sin tocar la base."""
    errores = []
    try:
        libro = load_workbook(BytesIO(archivo.read()), data_only=False)
    except Exception:
        return {}, ['El archivo no es un Excel válido (.xlsx).']

    usuarios = _leer_hoja(libro, 'Usuarios', USUARIOS_HEADERS, errores)
    parvulos = _leer_hoja(libro, 'Párvulos', PARVULOS_HEADERS, errores)
    autorizados = _leer_hoja(libro, 'Autorizados', AUTORIZADOS_HEADERS, errores, False)
    if sum(len(hoja) for hoja in (usuarios, parvulos, autorizados)) > MAX_FILAS:
        errores.append(f'El archivo supera el máximo total de {MAX_FILAS} filas.')

    payload = {
        'usuarios': [
            {
                'fila': fila['_fila'],
                'run': formatear_rut(fila['RUN']),
                'nombres': fila['Nombres'],
                'apellidos': fila['Apellidos'],
                'email': fila['Email'],
                'telefono': fila['Teléfono'],
                'rol': fila['Rol'].upper(),
                'sala_nivel': fila['Nivel sala'].upper(),
                'sala': fila['Sala'],
                'es_titular': fila['Es titular'].upper() not in ('NO', 'N', 'FALSE', '0'),
            }
            for fila in usuarios
        ],
        'parvulos': [
            {
                'fila': fila['_fila'],
                'run': formatear_rut(fila['RUN']),
                'nombres': fila['Nombres'],
                'apellidos': fila['Apellidos'],
                'fecha_nacimiento': fila['Fecha nacimiento'],
                'sala_nivel': fila['Nivel sala'].upper(),
                'sala': fila['Sala'],
                'titular_run': formatear_rut(fila['RUN apoderado titular']),
                'detalles_medicos': fila['Detalles médicos'],
                'contacto_nombre': fila['Contacto emergencia nombre'],
                'contacto_telefono': fila['Contacto emergencia teléfono'],
                'contacto_parentesco': fila['Contacto emergencia parentesco'],
            }
            for fila in parvulos
        ],
        'autorizados': [
            {
                'fila': fila['_fila'],
                'parvulo_run': formatear_rut(fila['RUN párvulo']),
                'autorizado_run': formatear_rut(fila['RUN autorizado']),
                'vigente_hasta': fila['Vigente hasta'],
            }
            for fila in autorizados
        ],
    }
    return payload, errores


# -----------------------------------------------------------------------------
# Validación
def _parsear_fecha(valor):
    texto = str(valor or '').strip()
    if not texto:
        return None
    fecha = parse_date(texto)
    if fecha is not None:
        return fecha
    fecha_hora = parse_datetime(texto)
    if fecha_hora is not None:
        return fecha_hora.date()
    for formato in ('%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            pass
    return None


def _validar_run(run, errores, prefijo):
    try:
        validar_rut_chileno(run)
        return True
    except Exception:
        errores.append(f'{prefijo}: RUN "{run}" no es válido.')
        return False


def _validar_sala(registro, errores, prefijo, obligatoria=False):
    sala = str(registro.get('sala') or '').strip()
    nivel = str(registro.get('sala_nivel') or '').strip().upper()
    niveles = dict(Usuario.NivelesSala.choices)
    if nivel and nivel not in niveles:
        errores.append(f'{prefijo}: nivel de sala "{nivel}" no es válido.')
        nivel = ''
    if sala:
        if not Sala.objects.filter(pk=sala, activa=True).exists():
            errores.append(f'{prefijo}: la sala "{sala}" no existe o está inactiva.')
            sala = ''
        elif not nivel:
            nivel = Usuario.Salas.nivel_de(sala) or ''
    if obligatoria and not sala and not nivel:
        errores.append(f'{prefijo}: indica una sala o un nivel válido.')
    registro['sala'] = sala
    registro['sala_nivel'] = nivel


def validar_filas(payload):
    """Valida RUN, roles, relaciones y salas; normaliza fechas y salas."""
    errores = []
    vistos = set()

    usuarios = payload.get('usuarios', [])
    for fila in usuarios:
        prefijo = f'Usuarios fila {fila["fila"]}'
        run = fila['run']
        if _validar_run(run, errores, prefijo):
            if run in vistos:
                errores.append(f'{prefijo}: RUN {run} repetido en el archivo.')
            vistos.add(run)
            if Usuario.objects.filter(rut=run).exists() or Usuario.objects.filter(username=run).exists():
                errores.append(f'{prefijo}: ya existe una cuenta con RUN {run}.')
        if not fila['nombres'] or not fila['apellidos']:
            errores.append(f'{prefijo}: nombres y apellidos son obligatorios.')
        if fila['rol'] not in ROLES_IMPORTABLES:
            errores.append(
                f'{prefijo}: rol "{fila["rol"]}" no permitido '
                f'(ADMIN, RECEPCION, DOCENTE, APODERADO).'
            )
        if fila['rol'] == Usuario.Roles.APODERADO:
            if Apoderado.objects.filter(rut=run).exists():
                errores.append(f'{prefijo}: ya existe un apoderado con RUN {run}.')
        if fila['rol'] == Usuario.Roles.DOCENTE:
            _validar_sala(fila, errores, prefijo, obligatoria=True)
        else:
            _validar_sala(fila, errores, prefijo)

    apoderados_nuevos = {
        fila['run']: fila for fila in usuarios
        if fila['rol'] == Usuario.Roles.APODERADO
    }
    parvulos = payload.get('parvulos', [])
    parvulos_vistos = set()
    parvulos_nuevos = set()
    for fila in parvulos:
        prefijo = f'Párvulos fila {fila["fila"]}'
        run = fila['run']
        if _validar_run(run, errores, prefijo):
            if run in parvulos_vistos:
                errores.append(f'{prefijo}: RUN {run} repetido en el archivo.')
            parvulos_vistos.add(run)
            parvulos_nuevos.add(run)
            if Parvulo.objects.filter(rut=run).exists():
                errores.append(f'{prefijo}: ya existe un párvulo con RUN {run}.')
        if not fila['nombres'] or not fila['apellidos']:
            errores.append(f'{prefijo}: nombres y apellidos son obligatorios.')
        fecha = _parsear_fecha(fila['fecha_nacimiento'])
        if fecha is None:
            errores.append(f'{prefijo}: fecha de nacimiento no válida.')
        else:
            fila['fecha_nacimiento'] = fecha.isoformat()
            if fecha > timezone.localdate():
                errores.append(f'{prefijo}: la fecha de nacimiento no puede ser futura.')
        _validar_sala(fila, errores, prefijo, obligatoria=True)

        titular_run = fila['titular_run']
        if _validar_run(titular_run, errores, prefijo):
            if titular_run in apoderados_nuevos:
                if not apoderados_nuevos[titular_run]['es_titular']:
                    errores.append(
                        f'{prefijo}: el apoderado {titular_run} del archivo no es titular.'
                    )
            elif not Apoderado.objects.filter(rut=titular_run, es_titular=True).exists():
                errores.append(
                    f'{prefijo}: no existe un apoderado titular con RUN {titular_run}.'
                )

    autorizados = payload.get('autorizados', [])
    conteo = {}
    pares_vistos = set()
    for fila in autorizados:
        prefijo = f'Autorizados fila {fila["fila"]}'
        parvulo_run = fila['parvulo_run']
        autorizado_run = fila['autorizado_run']
        _validar_run(parvulo_run, errores, prefijo)
        _validar_run(autorizado_run, errores, prefijo)
        par = (parvulo_run, autorizado_run)
        if par in pares_vistos:
            errores.append(f'{prefijo}: autorización repetida en el archivo.')
        pares_vistos.add(par)

        parvulo = None
        if parvulo_run in parvulos_nuevos:
            parvulo = next(p for p in parvulos if p['run'] == parvulo_run)
        else:
            parvulo = Parvulo.objects.filter(rut=parvulo_run).first()
        if parvulo is None:
            errores.append(f'{prefijo}: el párvulo {parvulo_run} no existe.')

        apoderado = None
        if autorizado_run in apoderados_nuevos:
            candidato = apoderados_nuevos[autorizado_run]
            if candidato['es_titular']:
                errores.append(
                    f'{prefijo}: {autorizado_run} figura como titular, no como autorizado.'
                )
            apoderado = candidato
        else:
            apoderado = Apoderado.objects.filter(
                rut=autorizado_run, es_titular=False
            ).first()
            if apoderado is None:
                errores.append(
                    f'{prefijo}: no existe un apoderado autorizado con RUN {autorizado_run}.'
                )

        fecha = _parsear_fecha(fila['vigente_hasta'])
        if fila['vigente_hasta'] and fecha is None:
            errores.append(f'{prefijo}: "Vigente hasta" no es una fecha válida.')
        fila['vigente_hasta'] = fecha.isoformat() if fecha else ''

        if parvulo is not None:
            clave = parvulo_run or f'fila-{fila["fila"]}'
            conteo[clave] = conteo.get(clave, 0) + 1

    for clave, cantidad_nueva in conteo.items():
        parvulo = Parvulo.objects.filter(rut=clave).first()
        existentes = (
            AutorizacionRetiro.objects.vigentes().filter(parvulo=parvulo).count()
            if parvulo is not None else 0
        )
        if existentes + cantidad_nueva > 3:
            errores.append(
                f'El párvulo {clave} superaría el máximo de 3 autorizados vigentes.'
            )

    return payload, errores


# -----------------------------------------------------------------------------
# Aplicación
def _password_aleatoria():
    """Contraseña aleatoria que cumple la política estricta del sistema."""
    alfabeto = string.ascii_lowercase + string.ascii_uppercase + string.digits + '!@#$%&*'
    while True:
        caracteres = [
            secrets.choice(string.ascii_lowercase),
            secrets.choice(string.ascii_uppercase),
            secrets.choice(string.digits),
            secrets.choice('!@#$%&*'),
        ]
        caracteres += [secrets.choice(alfabeto) for _ in range(10)]
        secrets.SystemRandom().shuffle(caracteres)
        password = ''.join(caracteres)
        try:
            validar_password_estricta(password)
            return password
        except Exception:
            continue


@transaction.atomic
def aplicar_importacion(registro, actor):
    """Aplica todo el payload en una sola transacción; devuelve el resultado."""
    payload = registro.payload
    creados = []
    passwords = {}

    for fila in payload.get('usuarios', []):
        password = _password_aleatoria()
        usuario = Usuario.objects.create_user(
            username=fila['run'],
            rut=fila['run'],
            password=password,
            email=fila.get('email', ''),
            first_name=fila['nombres'],
            last_name=fila['apellidos'],
            telefono=fila.get('telefono', ''),
            rol=fila['rol'],
            sala_nivel=fila.get('sala_nivel', ''),
            sala_id=fila.get('sala') or None,
            ultima_confirmacion=timezone.now(),
        )
        if fila['rol'] == Usuario.Roles.ADMINISTRADOR:
            usuario.is_staff = True
            usuario.is_superuser = True
            usuario.save(update_fields=['is_staff', 'is_superuser'])
        passwords[fila['run']] = password
        creados.append({
            'tipo': 'Usuario', 'run': fila['run'],
            'nombre': f'{fila["nombres"]} {fila["apellidos"]}',
            'contraseña': password, 'detalle': fila['rol'],
        })
        if fila['rol'] == Usuario.Roles.APODERADO:
            perfil = Apoderado.objects.create(
                usuario=usuario,
                rut=fila['run'],
                nombres=fila['nombres'],
                apellidos=fila['apellidos'],
                telefono_contacto=fila.get('telefono', ''),
                es_titular=bool(fila.get('es_titular', True)),
            )
            notificar_cuenta_creada(
                perfil, actor=actor, foto_pendiente=not bool(perfil.foto)
            )

    for fila in payload.get('parvulos', []):
        titular = Apoderado.objects.filter(rut=fila['titular_run']).first()
        Parvulo.objects.create(
            rut=fila['run'],
            nombre=fila['nombres'],
            apellido=fila['apellidos'],
            fecha_nacimiento=fila['fecha_nacimiento'],
            sala_nivel=fila['sala_nivel'],
            sala_id=fila.get('sala') or None,
            apoderado_titular=titular,
            detalles_medicos=fila.get('detalles_medicos', ''),
            contacto_emergencia_nombre=fila.get('contacto_nombre', ''),
            contacto_emergencia_telefono=fila.get('contacto_telefono', ''),
            contacto_emergencia_parentesco=fila.get('contacto_parentesco', ''),
        )
        creados.append({
            'tipo': 'Párvulo', 'run': fila['run'],
            'nombre': f'{fila["nombres"]} {fila["apellidos"]}',
            'contraseña': '', 'detalle': 'Foto pendiente',
        })

    for fila in payload.get('autorizados', []):
        parvulo = Parvulo.objects.filter(rut=fila['parvulo_run']).first()
        apoderado = Apoderado.objects.filter(rut=fila['autorizado_run']).first()
        autorizacion, _ = AutorizacionRetiro.objects.get_or_create(
            parvulo=parvulo,
            apoderado=apoderado,
            defaults={
                'fecha_vigencia': fila.get('vigente_hasta') or None,
                'creada_por': actor,
            },
        )
        if autorizacion.revocada:
            autorizacion.revocada = False
            autorizacion.fecha_revocacion = None
            autorizacion.motivo_revocacion = ''
            autorizacion.fecha_vigencia = fila.get('vigente_hasta') or None
            autorizacion.save(update_fields=[
                'revocada', 'fecha_revocacion', 'motivo_revocacion', 'fecha_vigencia'
            ])
        creados.append({
            'tipo': 'Autorizado', 'run': fila['autorizado_run'],
            'nombre': str(apoderado), 'contraseña': '',
            'detalle': f'Para {fila["parvulo_run"]}',
        })

    return {
        'creados': creados,
        'omitidos': [],
        'errores': [],
        'resumen': {
            'usuarios': len(payload.get('usuarios', [])),
            'parvulos': len(payload.get('parvulos', [])),
            'autorizados': len(payload.get('autorizados', [])),
        },
    }


# -----------------------------------------------------------------------------
# Excel de resultado
def generar_resultado(resultado):
    """Devuelve el .xlsx con contraseñas y detalle de lo aplicado."""
    libro = Workbook()
    principal = libro.active
    principal.title = 'Creados'
    principal.append(['Tipo', 'RUN', 'Nombre', 'Contraseña', 'Detalle'])
    for fila in resultado.get('creados', []):
        principal.append([
            fila.get('tipo', ''), fila.get('run', ''), fila.get('nombre', ''),
            fila.get('contraseña', ''), fila.get('detalle', ''),
        ])
    _estilo_encabezado(principal, 5)
    principal.column_dimensions['C'].width = 35
    principal.column_dimensions['D'].width = 24

    omitidos = libro.create_sheet('Omitidos')
    omitidos.append(['Tipo', 'RUN', 'Motivo'])
    for fila in resultado.get('omitidos', []):
        omitidos.append([fila.get('tipo', ''), fila.get('run', ''), fila.get('motivo', '')])
    _estilo_encabezado(omitidos, 3)

    errores = libro.create_sheet('Errores')
    errores.append(['Detalle'])
    for mensaje in resultado.get('errores', []):
        errores.append([mensaje])
    _estilo_encabezado(errores, 1)
    errores.column_dimensions['A'].width = 90

    salida = BytesIO()
    libro.save(salida)
    salida.seek(0)
    return salida
