"""Crea docentes, apoderados y 10 párvulos por cada una de las 10 salas."""
import base64
import hashlib
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from apoderado.models import Apoderado, AvisoRetiro
from docente.models import Parvulo
from recepcion.models import Retiro
from ...models import Sala, Usuario
from ...validators import calcular_dv, formatear_rut


# Contraseña única de demostración; se escribe también en usuarios_prueba.txt.
PASSWORD_PRUEBA = 'PruebaGesparvu2026!'
FOTO_1X1_PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=='
)

NOMBRES = [
    'Amalia', 'Benjamín', 'Camila', 'Domingo', 'Elena', 'Félix', 'Gabriela', 'Hugo',
    'Ignacia', 'Juan', 'Karina', 'Luis', 'Maite', 'Nicolás', 'Olivia', 'Pablo',
    'Quintín', 'Rocío', 'Santiago', 'Trinidad', 'Ursula', 'Vicente', 'Wenceslao', 'Ximena',
    'Yago', 'Zoe', 'Antonia', 'Bruno', 'Clara', 'Diego',
]
APELLIDOS = [
    'Aguirre', 'Bustos', 'Cárdenas', 'Díaz', 'Escobar', 'Fuentes', 'García', 'Herrera',
    'Ibarra', 'Jiménez', 'Klein', 'López', 'Morales', 'Navarro', 'Ortega', 'Pérez',
    'Quiroga', 'Ríos', 'Soto', 'Tapia', 'Ulloa', 'Vargas', 'Wagner', 'Yáñez',
    'Zamora', 'Araya', 'Castro', 'Durán', 'Farías', 'Gómez',
]


def _rut(cuerpo):
    """Devuelve un RUT ficticio con dígito verificador válido."""
    return formatear_rut(f'{cuerpo}{calcular_dv(str(cuerpo))}')


class Command(BaseCommand):
    """Población idempotente de datos de prueba del proyecto."""

    help = 'Crea 10 párvulos por sala (1 a 10) con un apoderado con usuario para cada uno.'

    def _crear_usuario(self, rut, nombres, apellidos, rol, nivel='', sala=''):
        """Crea o actualiza un usuario de prueba y asegura su contraseña."""
        sala_obj = Sala.objects.filter(pk=sala).first() if sala else None
        user, _ = Usuario.objects.get_or_create(
            username=rut,
            defaults={
                'rut': rut,
                'first_name': nombres,
                'last_name': apellidos,
                'email': f'{rut.split("-")[0]}@correo.cl',
                'telefono': '+56912345678',
                'rol': rol,
                'sala_nivel': nivel,
                'sala': sala_obj,
            },
        )
        user.rut = rut
        user.first_name = nombres
        user.last_name = apellidos
        user.rol = rol
        user.sala_nivel = nivel
        user.sala = sala_obj
        user.is_active = True
        user.set_password(PASSWORD_PRUEBA)
        user.save()
        return user

    def handle(self, *args, **options):
        """Ejecuta la creación y deja el archivo de credenciales en la raíz."""
        with transaction.atomic():
            admin = self._crear_usuario(
                _rut(90000001), 'María', 'Administradora', Usuario.Roles.ADMINISTRADOR
            )
            admin.is_superuser = True
            admin.is_staff = True
            admin.save()

            recepcionista = self._crear_usuario(
                _rut(90000002), 'Carlos', 'Recepción', Usuario.Roles.RECEPCION
            )

            rut_autorizado_ejemplo = _rut(94000001)
            usuario_autorizado = self._crear_usuario(
                rut_autorizado_ejemplo, 'Renata', 'Autorizada',
                Usuario.Roles.APODERADO,
            )
            autorizado_ejemplo, _ = Apoderado.objects.get_or_create(
                usuario=usuario_autorizado,
                defaults={
                    'rut': rut_autorizado_ejemplo,
                    'nombres': 'Renata',
                    'apellidos': 'Autorizada',
                    'telefono_contacto': '+56955555555',
                    'es_titular': False,
                },
            )
            autorizado_ejemplo.rut = rut_autorizado_ejemplo
            autorizado_ejemplo.nombres = 'Renata'
            autorizado_ejemplo.apellidos = 'Autorizada'
            autorizado_ejemplo.telefono_contacto = '+56955555555'
            autorizado_ejemplo.es_titular = False
            if not autorizado_ejemplo.foto:
                autorizado_ejemplo.foto.save(
                    'perfil-autorizado.png', ContentFile(FOTO_1X1_PNG), save=False
                )
            autorizado_ejemplo.save()

            primer_parvulo = None
            niveles = dict(Parvulo.Niveles.choices)
            for nivel, etiqueta_nivel in Parvulo.Niveles.choices:
                self._crear_usuario(
                    _rut(91000001 + list(Parvulo.Niveles.values).index(nivel)),
                    'Docente', etiqueta_nivel,
                    Usuario.Roles.DOCENTE, nivel, '',
                )

            filas_credenciales = []
            indice = 0

            for sala, etiqueta_sala in Usuario.Salas.choices:
                sala_obj = Sala.objects.get(pk=sala)
                nivel = sala_obj.nivel
                etiqueta_nivel = niveles[nivel]

                for _puesto in range(10):
                    indice += 1
                    nombre_nino = NOMBRES[(indice - 1) % len(NOMBRES)]
                    apellido_nino = APELLIDOS[(indice - 1) % len(APELLIDOS)]
                    nombre_apoderado = NOMBRES[(indice + 7) % len(NOMBRES)]
                    apellido_apoderado = APELLIDOS[(indice + 11) % len(APELLIDOS)]

                    rut_nino = _rut(92000000 + indice)
                    rut_apoderado = _rut(93000000 + indice)
                    usuario_apoderado = self._crear_usuario(
                        rut_apoderado, nombre_apoderado, apellido_apoderado,
                        Usuario.Roles.APODERADO,
                    )

                    apoderado, _ = Apoderado.objects.get_or_create(
                        usuario=usuario_apoderado,
                        defaults={
                            'rut': rut_apoderado,
                            'nombres': nombre_apoderado,
                            'apellidos': apellido_apoderado,
                            'telefono_contacto': '+56987654321',
                            'es_titular': True,
                        },
                    )
                    apoderado.rut = rut_apoderado
                    apoderado.nombres = nombre_apoderado
                    apoderado.apellidos = apellido_apoderado
                    apoderado.telefono_contacto = '+56987654321'
                    apoderado.es_titular = True
                    if not apoderado.foto:
                        apoderado.foto.save(
                            f'perfil-{rut_apoderado.replace("-", "")}.png',
                            ContentFile(FOTO_1X1_PNG),
                            save=False,
                        )
                    apoderado.save()

                    parvulo, _ = Parvulo.objects.get_or_create(
                        rut=rut_nino,
                        defaults={
                            'nombre': nombre_nino,
                            'apellido': apellido_nino,
                            'fecha_nacimiento': date(
                                2018 + indice % 4,
                                (indice % 12) + 1,
                                (indice % 27) + 1,
                            ),
                            'sala_nivel': nivel,
                            'sala': sala_obj,
                            'apoderado_titular': apoderado,
                            'contacto_emergencia_nombre': (
                                f'{nombre_apoderado} {apellido_apoderado}'
                            ),
                            'contacto_emergencia_telefono': '+56987654321',
                            'contacto_emergencia_parentesco': 'Apoderado titular',
                        },
                    )
                    parvulo.nombre = nombre_nino
                    parvulo.apellido = apellido_nino
                    parvulo.sala_nivel = nivel
                    parvulo.sala = sala_obj
                    parvulo.apoderado_titular = apoderado
                    parvulo.contacto_emergencia_nombre = (
                        f'{nombre_apoderado} {apellido_apoderado}'
                    )
                    parvulo.contacto_emergencia_telefono = '+56987654321'
                    parvulo.contacto_emergencia_parentesco = 'Apoderado titular'
                    parvulo.save()
                    if indice == 1:
                        primer_parvulo = parvulo

                    filas_credenciales.append(
                        ' | '.join([
                            etiqueta_sala,
                            etiqueta_nivel,
                            f'{nombre_nino} {apellido_nino} ({rut_nino})',
                            f'{nombre_apoderado} {apellido_apoderado}',
                            rut_apoderado,
                            PASSWORD_PRUEBA,
                        ])
                    )

            docentes = list(
                Usuario.objects.filter(
                    rol=Usuario.Roles.DOCENTE,
                    rut__startswith='9100000',
                ).order_by('rut')
            )

            # Retiro histórico del autorizado de ejemplo con aviso sin leer.
            if primer_parvulo is not None:
                primer_parvulo.terceros_autorizados.add(autorizado_ejemplo)
                hash_firma = hashlib.sha256(FOTO_1X1_PNG).hexdigest()
                retiro, _ = Retiro.objects.get_or_create(
                    parvulo=primer_parvulo,
                    retirado_por=autorizado_ejemplo,
                    hash_firma=hash_firma,
                    defaults={
                        'recepcionista': recepcionista,
                        'metodo_validacion': Retiro.Metodos.QR,
                        'firma_digital': ContentFile(
                            FOTO_1X1_PNG, name='firma-ejemplo.png'
                        ),
                    },
                )
                AvisoRetiro.objects.get_or_create(
                    retiro=retiro,
                    defaults={
                        'destinatario': primer_parvulo.apoderado_titular,
                        'leido': False,
                    },
                )
                primer_parvulo.estado_actual = Parvulo.Estados.RETIRADO
                primer_parvulo.save(update_fields=['estado_actual'])

        lineas = [
            'GESPARVU - Usuarios de prueba',
            'Contraseña para TODOS los usuarios: ' + PASSWORD_PRUEBA,
            'El usuario de acceso es el RUN indicado (sin puntos, con guion).',
            '',
            'ADMINISTRADOR Y RECEPCIÓN',
            f'Administrador: {admin.rut} | {admin.get_full_name()} | {PASSWORD_PRUEBA}',
            f'Recepción: {_rut(90000002)} | Carlos Recepción | {PASSWORD_PRUEBA}',
            '',
            'DOCENTES (uno por nivel; pueden elegir cualquiera de las 10 salas)',
            'Salas 1-2: Sala Cuna | Salas 3-6: Nivel Medio | Salas 7-10: Transición',
        ]
        for docente in docentes:
            lineas.append(
                f'{docente.get_sala_nivel_display()}: {docente.rut} | '
                f'{docente.get_full_name()} | {PASSWORD_PRUEBA}'
            )
        lineas.extend([
            '',
            'APODERADOS (uno por párvulo; 10 por sala)',
            'Sala | Nivel | Párvulo (RUN) | Apoderado | Usuario/RUN | Contraseña',
            *filas_credenciales,
            '',
            'APODERADO AUTORIZADO DE EJEMPLO',
            f'Autorizado: {rut_autorizado_ejemplo} | Renata Autorizada | {PASSWORD_PRUEBA}',
            'Asignado al primer párvulo de Sala 1, con un retiro histórico en su historial.',
            '',
        ])

        ruta = Path(settings.BASE_DIR) / 'usuarios_prueba.txt'
        ruta.write_text('\n'.join(lineas), encoding='utf-8')
        self.stdout.write(
            self.style.SUCCESS(
                f'Datos listos: 10 salas, {indice} párvulos, '
                f'{indice} apoderados y credenciales en {ruta.name}.'
            )
        )
