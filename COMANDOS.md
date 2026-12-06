# Comandos GESPARVU

Guia simple para usar GESPARVU en tu PC (Windows).

## 1) Encender GESPARVU (uso normal)

Abre una terminal PowerShell en la carpeta del proyecto y ejecuta:

```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

Luego abre en el navegador: `http://127.0.0.1:8000/`

Para apagar el servidor: vuelve a la terminal y presiona `Ctrl + C`.

## 2) Borrar todo y cargar los usuarios (paso a paso)

Usa esto cuando quieras dejar el sistema en cero y volver a cargar el equipo desde el Excel.

> Advertencia: esto borra la base de datos local y los archivos subidos (fotos/firmas en `media/`). No borra el codigo. Haz una copia de `db.sqlite3` y `media/` si necesitas conservar algo.

### A. Desde la terminal (PowerShell)

1. **Apagar el servidor** (si esta encendido): en la terminal donde corre, presiona `Ctrl + C`.

2. **Ir a la carpeta del proyecto** (ejemplo):
   ```powershell
   cd "C:\Users\tomas\Desktop\Proyectos Activos\gesparvu_limpio"
   ```

3. **Borrar la base de datos local**:
   ```powershell
   Remove-Item db.sqlite3 -Force
   ```

4. **Borrar y recrear la carpeta de archivos subidos** (`media/`):
   ```powershell
   Remove-Item media -Recurse -Force
   New-Item -ItemType Directory -Path media -Force | Out-Null
   ```

5. **Crear la base de datos limpia** (crea las tablas):
   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   ```

6. **Crear tu cuenta de administrador** (te pedira RUN, correo y clave):
   ```powershell
   .\.venv\Scripts\python.exe manage.py createsuperuser
   ```
   - El RUN se escribe sin puntos y con guion, por ejemplo: `12345678-9`.
   - La clave no se muestra mientras la escribes (es normal).

7. **Encender GESPARVU**:
   ```powershell
   .\.venv\Scripts\python.exe manage.py runserver
   ```

### B. Desde el menu del administrador (navegador)

8. **Inicia sesion** con la cuenta de administrador que creaste.

9. **Cargar el Excel con los usuarios y roles**:
   - En el menu ve a **Personas -> Usuarios**.
   - Haz clic en **Importar Excel**.
   - Selecciona el archivo `usuarios_equipo.xlsx` (esta en la raiz del proyecto). Ese archivo trae usuarios, parvulos y autorizaciones. Puede traer la columna **Clave temporal** (contraseña inicial); si se deja vacia, el sistema genera una por RUN.
   - Haz clic en **Validar y preparar carga**.
   - Revisa la vista previa. Si aparece un error, no se crea nada: corrige el Excel y vuelve a subirlo.
   - Si todo esta bien, haz clic en **Confirmar y aplicar carga**.

10. **Guardar las contraseñas temporales**:
    - Al confirmar, se muestra/descarga un **Excel de resultado** con las contraseñas temporales.
    - Tambien puedes verlas despues en **Personas -> Usuarios -> Importar Excel -> Historial de importaciones** (solo admin).
    - Entrega cada clave por un canal seguro. Al primer ingreso la persona debera cambiarla.
    - Los usuarios importados ingresan con su **RUN** (sin puntos y con guion, ejemplo `93000001-9`).

11. **Revisar** en **Personas -> Usuarios** que las cuentas y roles quedaron cargados. Las cuentas suspendidas/desactivadas se administran en **Personas -> Cuentas en suspension**.

Notas importantes:
- El Excel puede incluir `Clave temporal`. Si la defines, debe cumplir la politica: 8+ caracteres, mayuscula, minuscula, numero y simbolo. Ejemplos: `Admin123!`, `Recepcion123!`, `Docente123!`, `Apoderado123!`.
- Si eliges "Reutilizar y reactivar" una cuenta existente, **no se cambia su contraseña**.
- Formato de telefono: `+56912345678` (9 digitos, con `+56`).
- **Nota sobre `media/`:** es la carpeta donde la app guarda archivos subidos (fotos y firmas de retiro). Si se borra, hay que volver a crearla (el paso 4 ya lo hace). No se versiona en git.
- **No hagas esto para reiniciar:** no uses `flush`, no borres migraciones y no uses `crear_datos_prueba` para el reinicio real. El metodo correcto es borrar `db.sqlite3` + `media/` y volver a ejecutar `migrate`.

## 3) Casos puntuales (sin borrar todo)

- **Olvide la contraseña temporal:** revisa el Historial de importaciones (admin) o asigna una nueva contraseña desde la ficha del usuario.
- **Cuenta suspendida o desactivada:** menu **Personas -> Cuentas en suspension** -> reactivar (conserva historial y contraseña).
- **Corregir datos de un parvulo/apoderado:** editar su ficha. No borres la cuenta para "limpiar", porque se pierde historial.

## 4) Despliegue (Supabase + Docker + Render)

La guia completa esta en `DESPLIEGUE.md` (credenciales, donde guardarlas, validacion y troubleshooting).

Resumen rapido:
- **Supabase**: crea el proyecto (dev), copia la connection string **Session pooler (5432)** y ponla en `.env` como `DATABASE_URL=...?...sslmode=require`.
- **Validar local contra Supabase**:
  ```powershell
  .\.venv\Scripts\python.exe manage.py check
  .\.venv\Scripts\python.exe manage.py migrate
  .\.venv\Scripts\python.exe manage.py createsuperuser
  ```
- **Docker local** (usa tu `.env`):
  ```powershell
  docker compose build
  docker compose up -d
  ```
- **Render**: usa `render.yaml` o configura build/start:
  - Build: `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput`
  - Start: `daphne -b 0.0.0.0 -p $PORT guarderiaV1.asgi:application`
  - Variables minimas: `DEBUG=False`, `SECRET_KEY`, `DATABASE_URL` (session pooler), `ALLOWED_HOSTS=.onrender.com,...`, `CSRF_TRUSTED_ORIGINS=https://*.onrender.com`
- **Chat**: funciona en Render sin Redis con 1 instancia (canal en memoria). Redis es opcional para escalar.
- **Fotos/firmas en Render free**: usa Supabase Storage (variables `SUPABASE_S3_*`); el disco local se pierde al redeploy.

## 4) Archivos locales que no se suben a git

- `db.sqlite3` y `media/` (datos reales y archivos subidos).
- `excel_pruebas/` (Excel de prueba).
- `INSTALAR_EN_PC_NUEVA.txt` (guia local).

No subas datos personales ni bases de datos al repositorio.
