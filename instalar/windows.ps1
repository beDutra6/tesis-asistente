# Instalador del asistente de la monografía para Windows.
# Uso (en PowerShell):  irm https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/windows.ps1 | iex
$ErrorActionPreference = 'Stop'
$repo = 'git+https://github.com/beDutra6/tesis-asistente'

Write-Host ''
Write-Host 'Instalando el asistente de la monografía. Tarda uno o dos minutos...'

# 1. uv (instala Python y las dependencias solo)
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    powershell -NoProfile -ExecutionPolicy ByPass -c 'irm https://astral.sh/uv/install.ps1 | iex' | Out-Null
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

# 2. El programa (deja todo descargado para que Claude arranque rápido)
uv tool install --force --quiet $repo
if ($LASTEXITCODE -ne 0) { throw 'No se pudo instalar el programa.' }
$bin = (uv tool dir --bin).Trim()
& (Join-Path $bin 'tesis.exe') --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'El programa se instaló pero no arranca.' }

Write-Host ''
Write-Host 'Listo, el programa quedó instalado.'
Write-Host 'Ahora cerrá Claude por completo (también desde el ícono junto al reloj) y seguí con el paso 2 de las instrucciones.'
