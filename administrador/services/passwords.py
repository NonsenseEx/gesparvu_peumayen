"""Contraseñas temporales deterministas para cuentas creadas por importación.

La clave se deriva del RUN y de la SECRET_KEY del proyecto: es estable para
volver a mostrarla en el Excel de resultado, pero no se puede adivinar sin la
clave secreta. El primer ingreso obliga a cambiarla.
"""
import base64
import hashlib
import hmac

from django.conf import settings

from ..forms import validar_password_estricta

_PREFIJO = 'gesparvu:password-temporal:'
_SIMBOLOS = '!@#$%&*'


def password_temporal_para_run(run):
    """Devuelve una clave temporal que cumple la política estricta."""
    run = (run or '').strip()
    digest = hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        f'{_PREFIJO}{run}'.encode('utf-8'),
        hashlib.sha256,
    ).digest()
    # 12 bytes -> 16 caracteres base64 sin relleno; se recortan a 12.
    cuerpo = base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')[:12]
    # Garantiza mayúscula, minúscula, número y símbolo sin depender del azar.
    password = f'G{_SIMBOLOS[digest[0] % len(_SIMBOLOS)]}{cuerpo}9a'
    validar_password_estricta(password)
    return password
