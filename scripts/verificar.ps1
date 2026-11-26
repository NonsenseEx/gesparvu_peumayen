# Gate de verificacion de GESPARVU: check, migraciones, tests y templates.
# Uso: .\scripts\verificar.ps1
$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent $PSScriptRoot
$python = Join-Path $raiz '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }

Push-Location -LiteralPath $raiz
try {
    & $python manage.py check
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & $python manage.py makemigrations --check --dry-run
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & $python manage.py test
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    & $python scripts\verificar.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host 'VERIFICACION COMPLETA: los 4 pasos terminaron correctamente.' -ForegroundColor Green
}
finally {
    Pop-Location
}
