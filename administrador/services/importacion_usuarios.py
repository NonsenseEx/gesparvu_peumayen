"""Carga masiva de usuarios desde Excel, revisada y aplicada por administración.

La plantilla no incluye fotos. La clave temporal puede venir en el Excel
(columna opcional "Clave temporal") o generarse automáticamente por RUN; en
ambos casos se entrega en el Excel de resultado y debe cambiarse en el primer
ingreso. La foto queda pendiente para que cada apoderado la suba desde su portal.
"""
from datetime import date, datetime, timedelta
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

from ..models import EventoAuditoria, Sala, Usuario, NACIONALIDAD_DEFAULT, normalizar_nacionalidad
from ..validators import formatear_rut, validar_rut_chileno
from ..forms import validar_password_estricta
from .passwords import password_temporal_para_run

MAX_FILAS = 500
USUARIOS_HEADERS = (
    'RUN', 'Nombres', 'Apellidos', 'Email', 'Teléfono',
    'Rol', 'Nivel sala', 'Sala',
)
# Columnas opcionales al final de Usuarios. Los archivos antiguos de 8 columnas
# siguen siendo válidos y se interpretan como cuentas activas.
USUARIOS_COLUMNAS_OPCIONALES = ('Es titular', 'Estado', 'Motivo de baja', 'Clave temporal', 'Nacionalidad')
PARVULOS_COLUMNAS_OPCIONALES = ('Nacionalidad',)
ESTADOS_IMPORTABLES = {
    'ACTIVA': 'ACTIVA',
    'ACTIVO': 'ACTIVA',
    'ALTA': 'ACTIVA',
    'SUSPENDIDA': 'SUSPENDIDA',
    'SUSPENDIDO': 'SUSPENDIDA',
    'SUSPENSION': 'SUSPENDIDA',
    'DESACTIVADA': 'DESACTIVADA',
    'DESACTIVADO': 'DESACTIVADA',
    'DESACTIVACION': 'DESACTIVADA',
    'BAJA': 'DESACTIVADA',
}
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
        ('2', 'No incluyas fotos. La columna "Clave temporal" es opcional: si la dejas vacía, el sistema genera una clave por RUN.'),
        ('3', 'RUN con formato 12345678-9, sin puntos. Máximo 500 filas por hoja.'),
        ('4', 'Nivel sala: SALA_CUNA, NIVEL_MEDIO o TRANSICION. Sala: número 1 a 10.'),
        ('5', 'Fechas: AAAA-MM-DD o DD/MM/AAAA. Vigente hasta puede quedar vacía y no puede superar 1 año desde hoy.'),
        ('6', 'Todos los párvulos necesitan un apoderado titular existente o incluido en Usuarios.'),
        ('7', 'La carga es todo o nada: si hay errores, no se crea ningún registro.'),
        ('8', 'Cada cuenta se crea con una contraseña temporal: debe cambiarla en su primer ingreso.'),
        ('9', 'Clave temporal (si la defines) debe tener 8+ caracteres, mayúscula, minúscula, número y símbolo. Ej.: Apoderado123!'),
        ('10', 'Estado y Motivo de baja son opcionales. Estado: ACTIVA (por defecto), SUSPENDIDA o DESACTIVADA.'),
        ('11', 'Un administrador no puede importarse suspendido ni desactivado.'),
        ('12', 'Si el RUN ya existe como cuenta suspendida o desactivada, podrás omitirla o reutilizarla al confirmar. Reutilizar no cambia la contraseña.'),
        ('13', 'Nacionalidad (opcional): Chilena, Venezolana, Haitiana, Colombiana, Peruana, Boliviana, Argentina, Ecuatoriana, Brasileña, Otra o No informada. Si la dejas vacía, se registra como No informada.'),
    ]
    for fila, (titulo, detalle) in enumerate(texto, start=1):
        instrucciones.cell(row=fila, column=1, value=titulo).font = Font(bold=True)
        instrucciones.cell(row=fila, column=2, value=detalle).alignment = Alignment(wrap_text=True)
    instrucciones.column_dimensions['A'].width = 38
    instrucciones.column_dimensions['B'].width = 95

    usuarios = libro.create_sheet('Usuarios')
    encabezados_usuarios = USUARIOS_HEADERS + ('Estado', 'Motivo de baja', 'Clave temporal', 'Nacionalidad')
    usuarios.append(encabezados_usuarios)
    usuarios.append([
        '12.345.678-5', 'María', 'González', 'maria.gonzalez@colegio.cl',
        '+56 9 1234 5678', 'DOCENTE', 'SALA_CUNA', '1', 'ACTIVA', '', '', '',
    ])
    usuarios.append([
        '11.111.111-1', 'Ana', 'Pérez', 'ana.perez@correo.cl',
        '+56 9 8765 4321', 'APODERADO', '', '', 'ACTIVA', '', 'Apoderado123!', 'Chilena',
    ])
    _estilo_encabezado(usuarios, len(encabezados_usuarios))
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
    estados = DataValidation(
        type='list', formula1='"ACTIVA,SUSPENDIDA,DESACTIVADA"', allow_blank=True
    )
    usuarios.add_data_validation(estados)
    estados.add(f'I2:I{MAX_FILAS + 1}')

    nacionalidad_validacion = DataValidation(
        type='list',
        formula1='"Chilena,Venezolana,Haitiana,Colombiana,Peruana,Boliviana,Argentina,Ecuatoriana,Brasileña,Otra,No informada"',
        allow_blank=True,
    )
    usuarios.add_data_validation(nacionalidad_validacion)
    nacionalidad_validacion.add(f'L2:L{MAX_FILAS + 1}')

    parvulos = libro.create_sheet('Párvulos')
    encabezados_parvulos = PARVULOS_HEADERS + ('Nacionalidad',)
    parvulos.append(encabezados_parvulos)
    parvulos.append([
        '25.000.001-2', 'Benjamín', 'Soto', '2022-03-10', 'SALA_CUNA', '1',
        '11.111.111-1', 'Alergia al maní', 'Camila Soto', '+56 9 1111 2222', 'Tía', 'Chilena',
    ])
    _estilo_encabezado(parvulos, len(encabezados_parvulos))
    nacionalidad_parvulo = DataValidation(
        type='list',
        formula1='"Chilena,Venezolana,Haitiana,Colombiana,Peruana,Boliviana,Argentina,Ecuatoriana,Brasileña,Otra,No informada"',
        allow_blank=True,
    )
    parvulos.add_data_validation(nacionalidad_parvulo)
    nacionalidad_parvulo.add(f'L2:L{MAX_FILAS + 1}')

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


def _encabezados_coinciden(hoja, encabezados, columnas_extra=()):
    """Valida el encabezado y tolera columnas opcionales conocidas al final.

    La plantilla nueva no incluye "Es titular", pero se aceptan archivos
    anteriores que todavía la traigan. También se aceptan las columnas
    opcionales "Estado" y "Motivo de baja", en cualquier orden después de las
    columnas base.
    """
    celdas = tuple(_valor(celda) for celda in hoja[1])
    if celdas[:len(encabezados)] != encabezados:
        return False
    if not columnas_extra:
        return True
    extra = tuple(nombre for nombre in celdas[len(encabezados):] if nombre)
    if not extra:
        return True
    permitidas = set(columnas_extra)
    return (
        all(nombre in permitidas for nombre in extra)
        and len(set(extra)) == len(extra)
    )


def _leer_hoja(libro, nombre, encabezados, errores, obligatoria=True, columnas_extra=()):
    if nombre not in libro.sheetnames:
        if obligatoria:
            errores.append(f'Falta la hoja "{nombre}".')
        return []
    hoja = libro[nombre]
    if not _encabezados_coinciden(hoja, encabezados, columnas_extra):
        esperadas = list(encabezados)
        if columnas_extra:
            esperadas.append(f'opcionales: {", ".join(columnas_extra)}')
        errores.append(
            f'Encabezados de "{nombre}" incorrectos. '
            f'Se esperan: {", ".join(esperadas)}.'
        )
        return []
    nombres = tuple(encabezados) + tuple(columnas_extra)
    encabezado_real = tuple(_valor(celda) for celda in hoja[1])
    indices = {
        nombre: posicion
        for posicion, nombre in enumerate(encabezado_real)
        if nombre
    }
    filas = []
    for numero, fila in enumerate(hoja.iter_rows(min_row=2), start=2):
        valores = [_valor(celda) for celda in fila]
        if not any(valores[:len(encabezado_real)]):
            continue
        if any(celda.data_type == 'f' for celda in fila):
            errores.append(f'{nombre} fila {numero}: no se permiten fórmulas.')
            continue
        registro = {
            clave: valores[indices[clave]] if clave in indices else ''
            for clave in nombres
        }
        registro['_fila'] = numero
        filas.append(registro)
    if len(filas) > MAX_FILAS:
        errores.append(f'La hoja "{nombre}" supera el máximo de {MAX_FILAS} filas.')
    return filas[:MAX_FILAS]


def _normalizar_estado(valor):
    """Convierte el texto de la columna Estado al estado interno."""
    texto = str(valor or '').strip().upper()
    if not texto:
        return 'ACTIVA'
    return ESTADOS_IMPORTABLES.get(texto)


def parsear_archivo(archivo):
    """Lee el .xlsx y devuelve (payload, errores) sin tocar la base."""
    errores = []
    try:
        libro = load_workbook(BytesIO(archivo.read()), data_only=False)
    except Exception:
        return {}, ['El archivo no es un Excel válido (.xlsx).']

    usuarios = _leer_hoja(
        libro, 'Usuarios', USUARIOS_HEADERS, errores,
        columnas_extra=USUARIOS_COLUMNAS_OPCIONALES,
    )
    parvulos = _leer_hoja(
        libro, 'Párvulos', PARVULOS_HEADERS, errores,
        columnas_extra=PARVULOS_COLUMNAS_OPCIONALES,
    )
    autorizados = _leer_hoja(libro, 'Autorizados', AUTORIZADOS_HEADERS, errores, False)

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
                'estado': _normalizar_estado(fila.get('Estado')),
                'estado_texto': fila.get('Estado', '').strip(),
                'motivo_baja': fila.get('Motivo de baja', '').strip(),
                'clave_temporal': fila.get('Clave temporal', '').strip(),
                'nacionalidad': normalizar_nacionalidad(fila.get('Nacionalidad')),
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
                'nacionalidad': normalizar_nacionalidad(fila.get('Nacionalidad')),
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
        fila['conflicto'] = None

        existente = None
        if _validar_run(run, errores, prefijo):
            if run in vistos:
                errores.append(f'{prefijo}: RUN {run} repetido en el archivo.')
            vistos.add(run)
            existente = (
                Usuario.objects.filter(rut=run).first()
                or Usuario.objects.filter(username=run).first()
            )
            if existente is not None:
                if existente.rol != fila['rol']:
                    errores.append(
                        f'{prefijo}: ya existe una cuenta con RUN {run} y rol '
                        f'{existente.get_rol_display()}; el rol del archivo '
                        f'({fila["rol"]}) no coincide.'
                    )
                elif existente.is_active:
                    errores.append(
                        f'{prefijo}: ya existe una cuenta activa con RUN {run}.'
                    )
                elif (
                    fila['rol'] == Usuario.Roles.APODERADO
                    and not Apoderado.objects.filter(rut=run).exists()
                ):
                    errores.append(
                        f'{prefijo}: la cuenta existente con RUN {run} no tiene '
                        'perfil de apoderado; corrígela antes de reimportar.'
                    )
                else:
                    # Cuenta suspendida o desactivada: se ofrece omitirla o
                    # reutilizarla (sin cambiar rol ni contraseña).
                    fila['conflicto'] = {
                        'usuario_id': existente.pk,
                        'estado': existente.estado_cuenta_display,
                        'rol': existente.get_rol_display(),
                        'motivo': existente.motivo_baja,
                    }

        if not fila['nombres'] or not fila['apellidos']:
            errores.append(f'{prefijo}: nombres y apellidos son obligatorios.')
        if fila['rol'] not in ROLES_IMPORTABLES:
            errores.append(
                f'{prefijo}: rol "{fila["rol"]}" no permitido '
                f'(ADMIN, RECEPCION, DOCENTE, APODERADO).'
            )

        estado = fila.get('estado')
        if estado is None:
            errores.append(
                f'{prefijo}: estado "{fila.get("estado_texto", "")}" no válido '
                '(usa ACTIVA, SUSPENDIDA o DESACTIVADA).'
            )
            fila['estado'] = 'ACTIVA'
        elif estado != 'ACTIVA' and fila['rol'] == Usuario.Roles.ADMINISTRADOR:
            errores.append(
                f'{prefijo}: un administrador no puede importarse suspendido '
                'ni desactivado.'
            )
        if estado == 'ACTIVA' and fila.get('motivo_baja'):
            errores.append(
                f'{prefijo}: "Motivo de baja" solo aplica a cuentas '
                'suspendidas o desactivadas.'
            )

        clave = fila.get('clave_temporal', '')
        if clave:
            try:
                validar_password_estricta(clave)
            except Exception as exc:
                errores.append(f'{prefijo}: clave temporal inválida: {exc.messages[0] if hasattr(exc, "messages") else exc}')

        if fila['rol'] == Usuario.Roles.APODERADO:
            if (
                Apoderado.objects.filter(rut=run).exists()
                and fila['conflicto'] is None
            ):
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
                # El vínculo real se crea al guardar el párvulo; no se exige
                # que el Excel marque "Es titular" (ese estado es derivado).
                pass
            elif not Apoderado.objects.filter(rut=titular_run).exists():
                errores.append(
                    f'{prefijo}: no existe un apoderado con RUN {titular_run}.'
                )

    for run in sorted(vistos & parvulos_vistos):
        errores.append(
            f'El RUN {run} aparece como usuario y como párvulo; '
            'debe ser único en todo el archivo.'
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
            apoderado = apoderados_nuevos[autorizado_run]
        else:
            apoderado = Apoderado.objects.filter(rut=autorizado_run).first()
            if apoderado is None:
                errores.append(
                    f'{prefijo}: no existe un apoderado con RUN {autorizado_run}.'
                )

        fecha = _parsear_fecha(fila['vigente_hasta'])
        if fila['vigente_hasta'] and fecha is None:
            errores.append(f'{prefijo}: "Vigente hasta" no es una fecha válida.')
        elif fecha is not None:
            hoy = timezone.localdate()
            if fecha < hoy:
                errores.append(
                    f'{prefijo}: "Vigente hasta" no puede ser una fecha pasada.'
                )
            elif fecha > hoy + timedelta(days=365):
                errores.append(
                    f'{prefijo}: "Vigente hasta" no puede superar 1 año desde hoy.'
                )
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
def _estado_para_alta(fila):
    """Devuelve (activo, tipo_baja, etiqueta) según la columna Estado."""
    estado = fila.get('estado') or 'ACTIVA'
    if estado == 'SUSPENDIDA':
        return False, Usuario.TiposBaja.SUSPENSION, 'Suspendida (sin acceso)'
    if estado == 'DESACTIVADA':
        return False, Usuario.TiposBaja.DESACTIVACION, 'Desactivada (sin acceso)'
    return True, '', 'Pendiente de activación'


def _actualizar_perfil_apoderado(usuario, fila):
    """Crea o actualiza el perfil de apoderado sin tocar la cuenta."""
    perfil, creado = Apoderado.objects.get_or_create(
        usuario=usuario,
        defaults={
            'rut': fila['run'],
            'nombres': fila['nombres'],
            'apellidos': fila['apellidos'],
            'telefono_contacto': fila.get('telefono', ''),
            'nacionalidad': fila.get('nacionalidad') or NACIONALIDAD_DEFAULT,
            'foto_pendiente': True,
        },
    )
    if not creado:
        perfil.rut = fila['run']
        perfil.nombres = fila['nombres']
        perfil.apellidos = fila['apellidos']
        perfil.telefono_contacto = fila.get('telefono', '')
        perfil.nacionalidad = fila.get('nacionalidad') or perfil.nacionalidad or NACIONALIDAD_DEFAULT
        perfil.save(update_fields=[
            'rut', 'nombres', 'apellidos', 'telefono_contacto', 'nacionalidad',
        ])
    return perfil, creado


@transaction.atomic
def aplicar_importacion(registro, actor, reutilizar_filas=()):
    """Aplica todo el payload en una sola transacción; devuelve el resultado.

    Las cuentas existentes suspendidas o desactivadas solo se reutilizan si el
    administrador marcó explícitamente su fila. Reutilizar actualiza contacto,
    sala y perfil, y reactiva la cuenta; nunca cambia rol ni contraseña.
    """
    payload = registro.payload
    reutilizar = {str(valor) for valor in reutilizar_filas}
    creados = []
    reutilizados = []
    omitidos = []

    for fila in payload.get('usuarios', []):
        conflicto = fila.get('conflicto')
        if conflicto:
            if str(fila['fila']) not in reutilizar:
                omitidos.append({
                    'tipo': 'Usuario',
                    'run': fila['run'],
                    'motivo': (
                        f'Cuenta existente {conflicto.get("estado", "dada de baja")} '
                        'omitida por decisión de administración.'
                    ),
                })
                continue

            usuario = Usuario.objects.select_for_update().get(
                pk=conflicto['usuario_id']
            )
            anterior = usuario.estado_cuenta_display
            usuario.email = fila.get('email', '')
            usuario.first_name = fila['nombres']
            usuario.last_name = fila['apellidos']
            usuario.telefono = fila.get('telefono', '')
            usuario.sala_nivel = fila.get('sala_nivel', '')
            usuario.sala_id = fila.get('sala') or None
            usuario.is_active = True
            usuario.tipo_baja = ''
            usuario.baja_en = None
            usuario.baja_por = None
            usuario.reactivacion_prevista = None
            usuario.save(update_fields=[
                'email', 'first_name', 'last_name', 'telefono',
                'sala_nivel', 'sala', 'is_active', 'tipo_baja', 'baja_en',
                'baja_por', 'reactivacion_prevista',
            ])
            if fila['rol'] == Usuario.Roles.APODERADO:
                _actualizar_perfil_apoderado(usuario, fila)
            EventoAuditoria.objects.create(
                usuario=actor,
                accion=EventoAuditoria.Acciones.REACTIVACION_CUENTA,
                detalle=(
                    'reactivada por importación Excel (antes: '
                    f'{anterior}) · cuenta: {usuario.rut}'
                ),
            )
            reutilizados.append({
                'tipo': 'Usuario',
                'run': fila['run'],
                'nombre': f'{fila["nombres"]} {fila["apellidos"]}',
                'detalle': (
                    f'{fila["rol"]} · Reutilizada (antes: {anterior}); '
                    'conserva su contraseña actual'
                ),
            })
            continue

        clave_definida = (fila.get('clave_temporal') or '').strip()
        password = clave_definida or password_temporal_para_run(fila['run'])
        origen_clave = 'clave definida en Excel' if clave_definida else 'clave generada por RUN'
        activo, tipo_baja, etiqueta = _estado_para_alta(fila)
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
            is_active=activo,
            password_temporal=True,
            activacion_solicitada=False,
            tipo_baja=tipo_baja,
            motivo_baja=(
                '' if activo else fila.get('motivo_baja', '')
            ),
            baja_en=None if activo else timezone.now(),
            baja_por=None if activo else actor,
        )
        creados.append({
            'tipo': 'Usuario', 'run': fila['run'],
            'nombre': f'{fila["nombres"]} {fila["apellidos"]}',
            'contraseña': password,
            'detalle': f'{fila["rol"]} - {etiqueta} ({origen_clave})',
        })
        if fila['rol'] == Usuario.Roles.APODERADO:
            perfil, _creado = _actualizar_perfil_apoderado(usuario, fila)
            if activo:
                notificar_cuenta_creada(
                    perfil, actor=actor, foto_pendiente=not bool(perfil.foto)
                )

    for fila in payload.get('parvulos', []):
        titular = Apoderado.objects.filter(rut=fila['titular_run']).first()
        if titular is None:
            omitidos.append({
                'tipo': 'Párvulo',
                'run': fila['run'],
                'motivo': (
                    f'No se encontró un apoderado titular con RUN '
                    f'{fila["titular_run"]}; no se creó el párvulo.'
                ),
            })
            continue
        Parvulo.objects.create(
            rut=fila['run'],
            nombre=fila['nombres'],
            apellido=fila['apellidos'],
            fecha_nacimiento=fila['fecha_nacimiento'],
            nacionalidad=fila.get('nacionalidad') or NACIONALIDAD_DEFAULT,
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
        if parvulo is None or apoderado is None:
            omitidos.append({
                'tipo': 'Autorizado',
                'run': fila['autorizado_run'],
                'motivo': (
                    'No se encontró el párvulo o el apoderado autorizado; '
                    'no se creó la autorización.'
                ),
            })
            continue
        nueva_vigencia = (
            date.fromisoformat(fila['vigente_hasta'])
            if fila.get('vigente_hasta') else None
        )
        autorizacion, creada = AutorizacionRetiro.objects.get_or_create(
            parvulo=parvulo,
            apoderado=apoderado,
            defaults={
                'fecha_vigencia': nueva_vigencia,
                'creada_por': actor,
            },
        )
        if not creada:
            # Una recarga puede corregir la vigencia o reactivar una autorización.
            campos = {}
            if autorizacion.revocada:
                campos.update({
                    'revocada': False,
                    'fecha_revocacion': None,
                    'motivo_revocacion': '',
                })
            if autorizacion.fecha_vigencia != nueva_vigencia:
                campos['fecha_vigencia'] = nueva_vigencia
            if campos:
                for campo, valor in campos.items():
                    setattr(autorizacion, campo, valor)
                autorizacion.save(update_fields=list(campos))
        creados.append({
            'tipo': 'Autorizado', 'run': fila['autorizado_run'],
            'nombre': str(apoderado), 'contraseña': '',
            'detalle': f'Para {fila["parvulo_run"]}',
        })

    return {
        'creados': creados,
        'reutilizados': reutilizados,
        'omitidos': omitidos,
        'errores': [],
        'resumen': {
            'usuarios': len(payload.get('usuarios', [])),
            'parvulos': len(payload.get('parvulos', [])),
            'autorizados': len(payload.get('autorizados', [])),
            'reutilizados': len(reutilizados),
            'omitidos': len(omitidos),
        },
    }


# -----------------------------------------------------------------------------
# Excel de resultado
def generar_resultado(resultado):
    """Devuelve el .xlsx con contraseñas y detalle de lo aplicado."""
    libro = Workbook()
    principal = libro.active
    principal.title = 'Creados'
    principal.append(['Tipo', 'RUN', 'Nombre', 'Contraseña temporal', 'Detalle'])
    for fila in resultado.get('creados', []):
        principal.append([
            fila.get('tipo', ''), fila.get('run', ''), fila.get('nombre', ''),
            fila.get('contraseña', ''), fila.get('detalle', ''),
        ])
    _estilo_encabezado(principal, 5)
    principal.column_dimensions['C'].width = 35
    principal.column_dimensions['D'].width = 24

    reutilizados = libro.create_sheet('Reutilizados')
    reutilizados.append(['Tipo', 'RUN', 'Nombre', 'Detalle'])
    for fila in resultado.get('reutilizados', []):
        reutilizados.append([
            fila.get('tipo', ''), fila.get('run', ''),
            fila.get('nombre', ''), fila.get('detalle', ''),
        ])
    _estilo_encabezado(reutilizados, 4)
    reutilizados.column_dimensions['C'].width = 35
    reutilizados.column_dimensions['D'].width = 60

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
