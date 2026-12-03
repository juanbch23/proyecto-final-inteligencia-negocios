# Abre el reporte de Power BI apuntando a la carpeta del proyecto en ESTA PC.
#   powershell -ExecutionPolicy Bypass -File powerbi\abrir_powerbi.ps1
# 1. Escribe la ruta local en el parámetro RutaProyecto del modelo (expressions.tmdl).
# 2. Abre Recaudacion_Municipal.pbip con Power BI Desktop (versión Microsoft Store o instalador clásico).
# 3. Si se pasa -actualizar, espera a que cargue y refresca los datos (si no, pulsar "Actualizar" en Power BI).
param([switch]$actualizar)
$ErrorActionPreference = "Stop"
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$raiz = Split-Path -Parent $aqui
$pbip = Join-Path $aqui "Recaudacion_Municipal.pbip"
$expr = Join-Path $aqui "Recaudacion_Municipal.SemanticModel\definition\expressions.tmdl"

if (-not (Test-Path (Join-Path $raiz "data\gold\fact_siaf_muni_anio"))) {
    Write-Warning "No existe data\gold: ejecute primero ejecutar_todo.ps1 (o haga git pull, gold viene en el repo)."
}

# 1. Ruta del proyecto en esta PC
$utf8 = New-Object System.Text.UTF8Encoding($false)
$texto = [IO.File]::ReadAllText($expr, $utf8)
$nuevo = [regex]::Replace($texto, '(expression RutaProyecto = ")[^"]*(")', { param($m) $m.Groups[1].Value + $raiz + $m.Groups[2].Value })
if ($nuevo -ne $texto) { [IO.File]::WriteAllText($expr, $nuevo, $utf8) }
Write-Host "RutaProyecto = $raiz"

# 2. Power BI Desktop
$candidatos = @(
    "$env:LOCALAPPDATA\Microsoft\WindowsApps\PBIDesktopStore.exe",
    "$env:ProgramFiles\Microsoft Power BI Desktop\bin\PBIDesktop.exe",
    "${env:ProgramFiles(x86)}\Microsoft Power BI Desktop\bin\PBIDesktop.exe"
) | Where-Object { $_ -and (Test-Path $_) }
if (-not $candidatos) { throw "No se encontró Power BI Desktop. Instálelo desde Microsoft Store o https://powerbi.microsoft.com/desktop" }
Start-Process -FilePath @($candidatos)[0] -ArgumentList "`"$pbip`""
Write-Host "Abriendo $pbip"

if (-not $actualizar) {
    Write-Host "Cuando abra, pulse Inicio > Actualizar para cargar los datos de data\gold."
    return
}

# 3. Refresco automático por el motor local (necesita ADOMD.NET: viene con Office/SSMS)
[void][System.Reflection.Assembly]::LoadWithPartialName("Microsoft.AnalysisServices.AdomdClient")
$carpetas = @("$env:USERPROFILE\Microsoft\Power BI Desktop Store App\AnalysisServicesWorkspaces",
              "$env:LOCALAPPDATA\Microsoft\Power BI Desktop\AnalysisServicesWorkspaces") | Where-Object { Test-Path $_ }
$inicio = Get-Date
$conexion = $null
for ($i = 0; $i -lt 60 -and -not $conexion; $i++) {
    Start-Sleep -Seconds 5
    $f = Get-ChildItem $carpetas -Recurse -Filter msmdsrv.port.txt -ErrorAction SilentlyContinue |
         Where-Object { $_.LastWriteTime -gt $inicio } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $f) { continue }
    try {
        $puerto = [IO.File]::ReadAllText($f.FullName, [Text.Encoding]::Unicode).Trim()
        $c = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$puerto"
        $c.Open()
        $cmd = $c.CreateCommand(); $cmd.CommandText = "SELECT [CATALOG_NAME] FROM `$SYSTEM.DBSCHEMA_CATALOGS"
        $r = $cmd.ExecuteReader()
        if ($r.Read()) { $db = $r.GetValue(0); $conexion = $c }
        $r.Close()
    } catch { }
}
if (-not $conexion) { Write-Warning "No se pudo conectar al modelo: pulse Inicio > Actualizar en Power BI."; return }
$cmd = $conexion.CreateCommand()
$cmd.CommandText = '{"refresh":{"type":"full","objects":[{"database":"' + $db + '"}]}}'
$cmd.CommandTimeout = 1800
Write-Host "Actualizando datos..."
[void]$cmd.ExecuteNonQuery()
$conexion.Close()
Write-Host "Listo: datos cargados desde $raiz\data"
