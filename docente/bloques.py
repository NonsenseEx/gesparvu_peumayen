"""Bloques horarios de una hora para la asistencia escolar.

Mañana: 08:00 a 13:00 (5 bloques). Tarde: 14:00 a 18:00 (4 bloques).
Las funciones trabajan con una lista de objetos ``BloqueAsistencia`` para
poder usarse tanto en las vistas como en las migraciones de datos.
"""
from datetime import time

from django.utils import timezone

MATUTINO = 'MATUTINO'
VESPERTINO = 'VESPERTINO'

BLOQUES = (
    ('M0809', MATUTINO, time(8, 0), time(9, 0)),
    ('M0910', MATUTINO, time(9, 0), time(10, 0)),
    ('M1011', MATUTINO, time(10, 0), time(11, 0)),
    ('M1112', MATUTINO, time(11, 0), time(12, 0)),
    ('M1213', MATUTINO, time(12, 0), time(13, 0)),
    ('T1415', VESPERTINO, time(14, 0), time(15, 0)),
    ('T1516', VESPERTINO, time(15, 0), time(16, 0)),
    ('T1617', VESPERTINO, time(16, 0), time(17, 0)),
    ('T1718', VESPERTINO, time(17, 0), time(18, 0)),
)

INICIO_JORNADA = time(8, 0)
FIN_MATUTINO = time(13, 0)
INICIO_VESPERTINO = time(14, 0)
FIN_JORNADA = time(18, 0)


def sembrar_bloques(apps=None):
    """Crea o actualiza los 9 bloques; apto para migraciones de datos."""
    modelo = (
        apps.get_model('docente', 'BloqueAsistencia')
        if apps is not None
        else _modelo_bloque()
    )
    for orden, (codigo, tipo, inicio, fin) in enumerate(BLOQUES, start=1):
        modelo.objects.update_or_create(
            codigo=codigo,
            defaults={
                'tipo': tipo,
                'inicio': inicio,
                'fin': fin,
                'orden': orden,
            },
        )


def _modelo_bloque():
    from .models import BloqueAsistencia

    return BloqueAsistencia


def obtener_bloques():
    """Devuelve los bloques en orden cronológico."""
    return list(_modelo_bloque().objects.all())


def _como_hora(hora):
    if hora is None:
        return timezone.localtime().time()
    if isinstance(hora, str):
        return time.fromisoformat(hora)
    return hora


def bloque_para_hora(hora=None, bloques=None):
    """Devuelve ``(bloque, fuera_de_horario)`` según la hora real del registro.

    Antes de las 08:00 se usa el primer bloque; entre 13:00 y 14:00 se usa el
    último matutino y se marca como fuera de horario; después de las 18:00 se
    usa el último bloque vespertino.
    """
    bloques = list(bloques) if bloques is not None else obtener_bloques()
    if not bloques:
        return None, False

    hora = _como_hora(hora)
    if hora < INICIO_JORNADA:
        return bloques[0], False
    if FIN_MATUTINO <= hora < INICIO_VESPERTINO:
        matutinos = [bloque for bloque in bloques if bloque.tipo == MATUTINO]
        return (matutinos or bloques)[-1], True
    for bloque in bloques:
        if bloque.inicio <= hora < bloque.fin:
            return bloque, False
    return bloques[-1], False


def nota_fuera_de_horario(hora, bloque):
    """Observación automática cuando el registro cae en el intervalo 13-14."""
    hora = _como_hora(hora)
    etiqueta = bloque.etiqueta if bloque else ''
    return (
        f'Registro {hora.strftime("%H:%M")} · asignado al bloque {etiqueta} '
        'por fuera de horario.'
    )


def bloques_permitidos(fecha, hora=None, bloques=None):
    """Bloques que pueden marcarse: todos para fechas pasadas, iniciados para hoy."""
    bloques = list(bloques) if bloques is not None else obtener_bloques()
    hoy = timezone.localdate()
    if fecha < hoy:
        return bloques
    if fecha > hoy:
        return []

    permitidos = [
        bloque for bloque in bloques if bloque.inicio <= _como_hora(hora)
    ]
    if permitidos:
        return permitidos
    # Antes del inicio de jornada se permite al menos el bloque de fallback.
    candidato, _ = bloque_para_hora(hora, bloques)
    return [candidato] if candidato else []
