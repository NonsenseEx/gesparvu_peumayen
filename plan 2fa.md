# Plan 2FA y guía de prueba manual — GESPARVU Peumayén

Fecha: 27/11/2026 · Estado: **integrado en el repositorio, sin commit/push**.

> **Interruptor vigente:** el segundo factor quedó apagado por defecto con
> `HABILITAR_2FA=False` (variable de entorno o `.env`). Con el flag apagado no
> se pide el código al entrar, el menú oculta **Seguridad (2FA)** y las rutas
> `/login/2fa/` y `/seguridad/2fa/` redirigen sin mostrar el flujo. Los modelos,
> dispositivos y eventos se conservan: poner `HABILITAR_2FA=True` reactiva todo
> sin migraciones ni cambios de código.

## 1. Qué se integró

### Bloque A — Autorizados con vigencia y revocación

- Modelo intermedio `apoderado.AutorizacionRetiro` usado como `through` de
  `Parvulo.terceros_autorizados`. Guarda `fecha_vigencia`, `revocada`,
  `fecha_revocacion`, `motivo_revocacion`, `creada` y `creada_por`.
- Migración no destructiva: las relaciones M2M existentes se copian al modelo
  nuevo con `fecha_vigencia = NULL` (**sin vencimiento**). Nadie queda revocado
  por la migración.
- `fecha_vigencia` nueva: obligatoria, desde hoy y hasta 365 días después
  (inclusive hasta el final del día).
- Revocación = baja lógica (no borra la fila). Un autorizado vencido o revocado
  puede reactivarse con una fecha nueva sin duplicar la relación.
- Límite de 3 se aplica a autorizaciones **vigentes**.
- Portal del titular: formulario con fecha, estados `Vigente` / `Vencida` /
  `Revocada` / `Sin vencimiento` y botón **Revocar**.
- Administración: `administrador/parvulos/<id>/autorizados/`, solo rol
  `ADMINISTRADOR`, con revocación y auditoría `BAJA_AUTORIZADO`.
- Recepción: la validación del QR y la confirmación del retiro usan solo
  autorizaciones vigentes; las vencidas/revocadas se rechazan con `403` y
  `QR_RECHAZADO` indicando el motivo. El QR de titular y el consumo atómico
  del token no cambiaron.

### Bloque B — Recuperación de clave por correo

- Ya existían las URLs, las plantillas, el form por correo **o RUN** y la
  política estricta de contraseña; se agregó:
  - `PasswordResetRequestView`: throttle de 5 solicitudes por hora por IP +
    identificador, con respuesta genérica para no revelar si la cuenta existe.
  - `PasswordResetConfirmView`: auditoría `PASSWORD_RESET` cuando el enlace se
    usa con éxito.
  - Backend SMTP desde `.env` si hay credenciales; si no, consola (modo local).
  - `PASSWORD_RESET_TIMEOUT = 3600` (1 hora).

### Bloque C — Segundo factor TOTP (opcional)

- Dependencia `django-otp==1.7.5` (apps `django_otp`, `otp_totp`, `otp_static`).
- `login_view` hace `authenticate()` y, si el usuario tiene un `TOTPDevice`
  confirmado, **no** llama a `login()`: guarda un `dos_factores_pendiente` en
  sesión y redirige a `/login/2fa/`. Sin el código, las vistas `@login_required`
  siguen cerradas.
- `/login/2fa/` acepta código TOTP de 6 dígitos o código de respaldo; 5 fallos
  cierran la sesión pendiente. Cada fallo escribe `2FA_FALLIDO`.
- `/seguridad/2fa/`: genera QR `otpauth://` (con `qrcode`, ya disponible),
  pide el código para confirmar y entrega **8 códigos de respaldo una sola vez**.
  Para desactivar exige contraseña actual **y** un código vigente.
- Eventos de auditoría nuevos: `2FA_ACTIVAR`, `2FA_DESACTIVAR`, `2FA_FALLIDO`
  y `PASSWORD_RESET`.
- Enlace **Seguridad (2FA)** en el menú del usuario de `base.html`.
- Es **opt-in**: quien no activa 2FA entra con usuario + contraseña como antes.

---

## 2. Preparación antes de probar

```powershell
cd "C:\Users\tomas\Desktop\Proyectos Activos\gesparvu_limpio"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Comprobaciones rápidas:

```powershell
.\scripts\verificar.ps1
```

Si quieres correo real en la recuperación, agrega a `.env`:

```dotenv
EMAIL_HOST_USER=tu-correo@gmail.com
EMAIL_HOST_PASSWORD=contraseña-de-aplicación
DEFAULT_FROM_EMAIL=tu-correo@gmail.com
```

Sin esas variables el correo se imprime en la consola de `runserver` (funciona
igual para probar el enlace).

---

## 3. Prueba manual A — usuario nuevo, sin 2FA

1. Abre `http://127.0.0.1:8000/registro/`.
2. Completa: RUN con formato `12345678-9`, nombres, apellidos, correo,
   teléfono `+569...`, **foto de perfil** y contraseña fuerte, por ejemplo
   `PruebaSegura123!` (minúscula, mayúscula, número y símbolo).
3. Al guardar debes entrar directo al portal del apoderado, **sin** pasar por
   `/login/2fa/`.
4. En la barra superior, abre el menú con tu nombre → **Seguridad (2FA)**.
5. Verás “Activar segundo factor” → clic en **Generar código QR**.
6. Escanea el QR con Google Authenticator / Authy / Aegis. Si no puedes
   escanear, copia el texto `otpauth://...` que aparece bajo el QR.
7. Escribe el código de 6 dígitos de la app → **Confirmar activación**.
8. Aparece un aviso con **8 códigos de respaldo**. Cópialos a otro lugar:
   no volverán a mostrarse.
9. Cierra sesión.
10. Inicia sesión con tu RUN y contraseña. Resultado esperado:
    - Redirección a `http://127.0.0.1:8000/login/2fa/`.
    - Si abres otra pestaña y pides `/apoderado/`, te manda al login.
11. Escribe el código actual de la app → **Verificar e ingresar**. Debes entrar
    al portal.
12. En **Auditoría** (`/admin/administrador/eventoauditoria/`) deben aparecer
    `2FA_ACTIVAR` y `LOGIN` con “Inicio de sesión verificado con segundo factor”.

---

## 4. Prueba manual B — usuario ya creado con verificación pendiente

Esta prueba simula a alguien que ya tiene 2FA activo, puso usuario y contraseña
pero todavía no escribió el código.

1. Cierra sesión si estás dentro.
2. Inicia sesión con una cuenta que ya tenga 2FA. Quedas en `/login/2fa/`.
3. **No escribas el código todavía.** En otra pestaña intenta abrir
   `/dashboard/`, `/apoderado/` o `/seguridad/2fa/`.
   - Resultado esperado: redirección al login (la sesión es “pendiente”, no
     autenticada).
4. Vuelve a `/login/2fa/` y escribe un código erróneo (por ejemplo `000000`).
   - Resultado esperado: mensaje “El código no es válido”, sigues en la pantalla
     y el contador de la sesión pendiente aumenta.
   - Repite hasta 5 fallos: al quinto vuelves a `/login/` y la sesión pendiente
     se borra.
5. Reinicia el login y usa uno de los códigos de respaldo guardados.
   - Resultado esperado: entra correctamente.
6. Cierra sesión, vuelve a iniciar sesión y usa **el mismo código de respaldo**.
   - Resultado esperado: falla (los códigos son de un solo uso).
7. Con la sesión ya autenticada, entra a **Seguridad (2FA)**:
   - Primero prueba **Desactivar** con contraseña incorrecta + código válido:
     debe mostrar error y el dispositivo sigue activo.
   - Luego con contraseña correcta + código válido: se desactiva.
8. Cierra sesión y vuelve a entrar: ahora debe ir directo al panel, sin
   `/login/2fa/`.

> Cómo dejar “pendiente” a un usuario existente sin esperar a que expire el
> código: simplemente haz login hasta `/login/2fa/` y detente ahí. Ese estado
> vive en la sesión del navegador; al cerrar la pestaña o caducar la sesión se
> pierde y hay que empezar de nuevo.

---

## 5. Prueba manual C — recuperación de clave

1. Cierra sesión y abre `/password-reset/`.
2. Escribe el correo de una cuenta activa (o su RUN) → **Enviar**.
3. Abre el correo (o revisa la consola de `runserver` si no configuraste SMTP).
   El enlace es `http://127.0.0.1:8000/password-reset/<uid>/<token>/`.
4. Ábrelo: Django redirige a `.../set-password/`. Escribe dos veces una clave
   fuerte, por ejemplo `CambioClave789!`.
5. Resultado esperado: pantalla “completado” y login con la clave nueva.
6. Repite con una clave débil (`123456`): el formulario debe rechazarla y la
   clave anterior debe seguir funcionando.
7. Envía 7 solicitudes seguidas para el mismo correo: solo llegan 5 correos;
   las demás muestran la misma pantalla “enviado”.
8. Usa un RUN de usuario inactivo o sin correo: no debe llegar nada.

---

## 6. Prueba manual D — vigencia y revocación de autorizados

1. Entra como **apoderado titular** → menú **Autorizados** → elige un párvulo.
2. Asigna un autorizado registrado (activo, con foto) con fecha de hoy + 30 días.
   - Resultado esperado: badge **Vigente** y fecha en formato `dd/mm/aaaa`.
3. Intenta asignar la misma persona otra vez: el formulario debe decir que ya
   está autorizado.
4. Prueba una fecha pasada y una a 366 días: ambas deben ser rechazadas.
5. Haz clic en **Revocar**. El badge pasa a **Revocada** y el botón desaparece.
6. Vuelve a asignar la misma persona con fecha nueva: no se duplica la fila,
   vuelve a estar **Vigente**.
7. Como **administrador**, abre `/administrador/parvulos/<id>/autorizados/`
   (o el botón **Autorizados** en el listado de párvulos) y revoca. El detalle
   debe decir “Revocada por administración”.
8. Como **recepción**, intenta abrir esa misma URL: `403`.
9. Para probar vencimiento sin esperar, ejecuta en shell:

```powershell
.\.venv\Scripts\python.exe manage.py shell -c "from apoderado.models import AutorizacionRetiro; from django.utils import timezone; from datetime import timedelta; AutorizacionRetiro.objects.filter(pk=1).update(fecha_vigencia=timezone.localdate()-timedelta(days=1))"
```

10. Genera un QR con esa cuenta de tercero y escánalo en `/recepcion/`:
    el párvulo no debe aparecer en la lista y la confirmación del retiro debe
    devolver `403` con “autorización vencida”.

---

## 7. Checklist rápido

| Prueba | Resultado esperado |
|---|---|
| Usuario nuevo sin 2FA | Entra directo al portal |
| Alta de 2FA | QR + confirmación + 8 respaldos visibles una vez |
| Login con 2FA | Pasa por `/login/2fa/`; sin código no hay panel |
| Código erróneo | No autentica; 5 fallos cierran la sesión pendiente |
| Código de respaldo | Funciona una sola vez |
| Desactivar | Exige contraseña + código |
| Recuperación | Correo/RUN, token 1 h, clave fuerte, auditoría |
| Autorizados | Fecha 0–365 días, revocación lógica, 403 en recepción |
| Gate | `.\scripts\verificar.ps1` → `VERIFICACION COMPLETA` |

## 8. Notas importantes

- El correo es **solo transaccional de autenticación**. Las notificaciones
  in-app siguen sin correo ni SMS.
- 2FA es opcional para todos los roles en este tramo.
- El docente sigue trabajando siempre en el período activo; nada de esto
  introduce selectors históricos.
- `?sala=3`, las firmas de retiro, los roles con `403`, la firma del docente en
  Excel y la vista diaria de recepción se conservaron.
- Los cambios quedaron en el árbol de trabajo. **No se hizo commit ni push.**
  Cuando lo autorices: `feat: autorizados con vigencia, recuperación de clave y segundo factor TOTP`.
