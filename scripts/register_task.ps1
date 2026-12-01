<#
.SYNOPSIS
  Registra ml-ofertas en el Programador de tareas de Windows para que corra cada N minutos.

.EXAMPLE
  # Desde la raiz del repo, con el venv ya creado (ver README):
  powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1 -IntervaloMinutos 30

.EXAMPLE
  # Borrar la tarea
  powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1 -Eliminar
#>
param(
    [ValidateRange(5, 1440)]
    [int]$IntervaloMinutos = 30,
    [string]$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [string]$NombreTarea = "ml-ofertas",
    [switch]$DryRun,
    [switch]$Eliminar
)

$ErrorActionPreference = "Stop"

if ($Eliminar) {
    Unregister-ScheduledTask -TaskName $NombreTarea -Confirm:$false
    Write-Host "Tarea '$NombreTarea' eliminada."
    exit 0
}

$exe = Join-Path $Repo ".venv\Scripts\ml-ofertas.exe"
if (-not (Test-Path $exe)) {
    throw "No encuentro $exe. Crea el venv e instala el paquete primero (ver README)."
}
if (-not (Test-Path (Join-Path $Repo ".env"))) {
    throw "Falta $Repo\.env con las credenciales (copia .env.example)."
}

$argumentos = "run"
if ($DryRun) { $argumentos = "run --dry-run" }

$accion = New-ScheduledTaskAction -Execute $exe -Argument $argumentos -WorkingDirectory $Repo
$disparador = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervaloMinutos) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$opciones = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20)

Register-ScheduledTask -TaskName $NombreTarea -Action $accion -Trigger $disparador -Settings $opciones `
    -Description "Monitor de ofertas de Mercado Libre (ml-ofertas) cada $IntervaloMinutos minutos" -Force | Out-Null

Write-Host "Tarea '$NombreTarea' registrada: '$exe $argumentos' cada $IntervaloMinutos min en $Repo."
Write-Host "Logs: $Repo\logs\ml-ofertas.log  |  Probar ya: Start-ScheduledTask -TaskName $NombreTarea"
