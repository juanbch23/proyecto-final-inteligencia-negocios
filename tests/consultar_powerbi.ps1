# Ejecuta una consulta DAX contra el modelo abierto en Power BI Desktop y devuelve JSON.
#   powershell -File tests\consultar_powerbi.ps1 -archivo consulta.dax
# Busca el puerto del motor local de Power BI Desktop (versión Microsoft Store o instalador clásico).
# Necesita ADOMD.NET (viene con SSMS, Excel/Office o el instalador de Analysis Services).
param([string]$archivo, [string]$consulta)
$ErrorActionPreference = "Stop"
[void][System.Reflection.Assembly]::LoadWithPartialName("Microsoft.AnalysisServices.AdomdClient")
$carpetas = @("$env:USERPROFILE\Microsoft\Power BI Desktop Store App\AnalysisServicesWorkspaces",
              "$env:LOCALAPPDATA\Microsoft\Power BI Desktop\AnalysisServicesWorkspaces") | Where-Object { Test-Path $_ }
$f = Get-ChildItem $carpetas -Recurse -Filter msmdsrv.port.txt -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $f) { throw "No hay un Power BI Desktop abierto (no se encontró msmdsrv.port.txt)." }
$puerto = [IO.File]::ReadAllText($f.FullName, [Text.Encoding]::Unicode).Trim()
if ($archivo) { $consulta = [IO.File]::ReadAllText($archivo, [Text.Encoding]::UTF8) }
$c = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$puerto"
$c.Open()
$cmd = $c.CreateCommand(); $cmd.CommandText = $consulta; $cmd.CommandTimeout = 900
$r = $cmd.ExecuteReader()
$cols = @(); for ($i = 0; $i -lt $r.FieldCount; $i++) { $cols += $r.GetName($i) }
$filas = New-Object System.Collections.ArrayList
while ($r.Read()) {
    $o = [ordered]@{}
    for ($i = 0; $i -lt $r.FieldCount; $i++) { $v = $r.GetValue($i); if ($v -is [DBNull]) { $v = $null }; $o[$cols[$i]] = $v }
    [void]$filas.Add([pscustomobject]$o)
}
$c.Close()
[Console]::OutputEncoding = [Text.Encoding]::UTF8
ConvertTo-Json -InputObject @($filas) -Depth 3 -Compress
