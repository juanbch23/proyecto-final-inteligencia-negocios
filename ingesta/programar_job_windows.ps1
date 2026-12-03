# Programa el job de ingesta para que corra solo todos los días (Programador de tareas de Windows).
#
#   Programar:  powershell -ExecutionPolicy Bypass -File programar_job_windows.ps1
#   Otra hora:  powershell -ExecutionPolicy Bypass -File programar_job_windows.ps1 -Hora "03:30"
#   Quitarlo:   powershell -ExecutionPolicy Bypass -File programar_job_windows.ps1 -Quitar
#   Probarlo ya: Start-ScheduledTask -TaskName "Job_Ingesta_Bronce_Municipalidades"
#
# Cada corrida deja su rastro en data\audit\ingesta\ (auditoria_carga.csv,
# auditoria_ejecuciones.csv y logs\job_<fecha>.log).
param(
    [string]$Hora = "02:00",
    [switch]$Quitar
)
$NombreTarea = "Job_Ingesta_Bronce_Municipalidades"

if ($Quitar) {
    Unregister-ScheduledTask -TaskName $NombreTarea -Confirm:$false
    Write-Output "Tarea '$NombreTarea' eliminada."
    return
}

$CarpetaIngesta = $PSScriptRoot
$Python = (Get-Command python).Source
$Accion = New-ScheduledTaskAction -Execute $Python -Argument "job_ingesta_bronce.py" -WorkingDirectory $CarpetaIngesta
$Disparador = New-ScheduledTaskTrigger -Daily -At $Hora
$Ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3)

Register-ScheduledTask -TaskName $NombreTarea -Action $Accion -Trigger $Disparador -Settings $Ajustes `
    -Description "Descubre (scraping/sondeo) y descarga SIAF, SISMEPRE y RENAMU a la capa bronce con auditoria de carga" -Force | Out-Null
Write-Output "Tarea '$NombreTarea' programada todos los dias a las $Hora."
Write-Output "Python: $Python | Carpeta: $CarpetaIngesta"
