# COMANDOS · GESPARVU Peumayén

Guía corta de comandos para desarrollo y operación local. Ejecuta siempre con el
Python del proyecto (`.venv`), no con el Python del sistema.

```powershell
.\.venv\Scripts\python.exe --version
```

> **Advertencia:** no uses `manage.py flush` para "empezar de cero".
> `flush` borra los datos pero deja las migraciones marcadas como aplicadas, así
> que las siembras de salas y períodos **no vuelven a ejecutarse**. La base queda
> sin las 10 salas ni los períodos escolares. Para un reinicio real usa el
> procedimiento de la sección [Reiniciar todos los datos locales](#reiniciar-todos-los-datos-locales).

---

## 1. Verificación y pruebas

```powershell
# Revisión rápida de configuración
.\.venv\Scripts\python.exe manage.py check

# Comprobar que no falten migraciones
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run

# Pruebas completas (usan una base temporal; no tocan db.sqlite3)
.\.venv\Scripts\python.exe manage.py test

# Gate completo: check + migraciones + tests + plantillas
.\scripts\verificar.ps1
```

Resultado esperado del gate:

```text
VERIFICACION COMPLETA: los 4 pasos terminaron correctamente.
```

## 2. Base de datos

```powershell
# Aplicar migraciones pendientes
.\.venv\Scripts\python.exe manage.py migrate --noinput

# Crear migraciones tras cambiar modelos (revisar siempre el archivo generado)
.\.venv\Scripts\python.exe manage.py makemigrations
```

Las migraciones siembran las 10 salas y los períodos 2026-1, 2026-2, 2027-1 y
2027-2. El período activo inicial es 2026-2.

## 3. Levantar la aplicación

```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

Abre <http://127.0.0.1:8000/>.

Variables opcionales:

| Variable | Uso |
| --- | --- |
| `HABILITAR_2FA=True` | Vuelve a mostrar el segundo factor. Por defecto está apagado. |
| `REDIS_URL=redis://host:6379/0` | Canal de mensajería para varios procesos. Vacío usa memoria. |
| `DEBUG=True` | Solo para desarrollo local. |
| `ALLOWED_HOSTS=...` | Hosts permitidos, separados por coma. |

## 4. Importación masiva desde Excel

La plantilla oficial se descarga desde **Usuarios → Descargar plantilla**.
La hoja `Usuarios` acepta las columnas opcionales `Estado` y `Motivo de baja`:

- `ACTIVA` (o vacío): la cuenta se crea habilitada.
- `SUSPENDIDA`: se crea sin acceso, con tipo de baja temporal.
- `DESACTIVADA`: se crea sin acceso, con baja definitiva.
- Un `ADMIN` **no** puede importarse suspendido ni desactivado.

Archivos antiguos de 8 columnas siguen siendo válidos y se interpretan como
cuentas activas. Al confirmar, si un RUN ya existe:

- cuenta **activa** o rol distinto → error de validación;
- cuenta **suspendida/desactivada** → aparece como conflicto y puedes elegir
  **Omitir** o **Reutilizar y reactivar**. Reutilizar actualiza contacto, sala y
  perfil, pero **no cambia el rol ni la contraseña** de la cuenta.

Para regenerar los Excel de prueba en `excel_pruebas/` (carpeta ignorada por Git):

```powershell
.\.venv\Scripts\python.exe scripts\generar_excels_prueba.py
```

Archivos útiles:

| Archivo | Contenido |
| --- | --- |
| `equipo_prueba_v2.xlsx` | Carga válida de ejemplo. |
| `equipo_estados_cuenta.xlsx` | Cuentas activas, suspendidas y desactivadas. |
| `equipo_reimportacion.xlsx` | Mismos RUN para probar conflictos y duplicados. |
| `equipo_errores_validacion.xlsx` | Errores variados de validación. |
| `equipo_autorizaciones_invalidas.xlsx` | Errores de autorizaciones. |
| `equipo_formulas.xlsx` | Fórmulas prohibidas. |
| `equipo_limite_500.xlsx` / `equipo_limite_501.xlsx` | Límite de filas por hoja. |

## 5. Crear el primer administrador

En una base limpia no existe ningún usuario. La importación Excel exige un
`ADMIN`, así que crea uno antes de cargar archivos:

```powershell
.\.venv\Scripts\python.exe manage.py shell
```

Dentro del shell:

```python
from getpass import getpass
from administrador.models import Usuario

clave = getpass('Clave del admin: ')
Usuario.objects.create_superuser(
    username='admin',
    rut='99000001-8',
    email='admin@ejemplo.cl',
    rol='ADMIN',
    password=clave,
)
exit()
```

El login es `admin`. Los usuarios importados ingresan con su RUN, sin puntos y
con guion (por ejemplo `95000001-5`).

## 6. Reiniciar todos los datos locales

Esto **borra todas las cuentas, párvulos, retiros, mensajes, auditoría y fotos**.
Úsalo solo en desarrollo o en una instalación de prueba. Haz una copia de
seguridad si hay datos que quieras conservar.

1. Detén el servidor con `Ctrl+C`.
2. (Opcional) Copia la base y los archivos:

   ```powershell
   Copy-Item db.sqlite3 "db.respaldo-$(Get-Date -Format yyyyMMdd-HHmm).sqlite3"
   Copy-Item media "media.respaldo-$(Get-Date -Format yyyyMMdd-HHmm)" -Recurse
   ```

3. Borra la base y los archivos subidos:

   ```powershell
   Remove-Item -LiteralPath db.sqlite3 -Force
   Remove-Item -LiteralPath media -Recurse -Force
   ```

4. Recrea la base con las siembras:

   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate --noinput
   New-Item media -ItemType Directory -Force | Out-Null
   ```

5. Crea el primer administrador (sección 5).
6. Levanta la app e importa el Excel con los datos reales o de prueba.

> No uses `flush`, `manage.py crear_datos_prueba` ni borres migraciones para
> reiniciar. El procedimiento soportado es eliminar `db.sqlite3` y volver a
> ejecutar `migrate`.

## 7. Reset solo de contraseñas o datos puntuales

No hay comando de "reset de contraseñas" en producción. Para casos puntuales:

- **Contraseña temporal olvidada:** administración puede reactivar la cuenta y
  volver a generar el acceso desde la ficha del usuario.
- **Cuenta suspendida o desactivada:** usa **Cuentas en suspensión** en el menú
  de Personas. Reactivar conserva el historial y la contraseña actual.
- **Datos de un párvulo o apoderado:** corrige desde su ficha; no borres la
  cuenta para "limpiar" porque se perderían retiros y auditoría.

## 8. Archivos que no se versionan

Estos archivos son locales y están en `.gitignore`:

- `db.sqlite3` y `media/` (datos y archivos subidos);
- `excel_pruebas/` y los Excel de prueba de la raíz;
- `INSTALAR_EN_PC_NUEVA.txt` (instructivo local de instalación).

No hagas `git add -f` de esos archivos ni subas datos personales al repositorio.
