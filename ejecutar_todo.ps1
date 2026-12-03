# UN SOLO COMANDO para todo el proyecto (arquitectura medallón en Docker):
#   1) job de ingesta (scraping + descarga controlada + auditoría)  -> data/raw, data/audit/ingesta
#   2) bronze -> silver -> gold (PySpark)                            -> data/bronze, data/silver, data/gold
#   3) 6 dashboards HTML desde gold                                  -> notebooks/dashboards/*.html
#   4) verificación independiente (pandas sobre los CSV originales)  -> data/audit/verificacion_cifras.csv
#
#   powershell -ExecutionPolicy Bypass -File ejecutar_todo.ps1
#   powershell -ExecutionPolicy Bypass -File ejecutar_todo.ps1 -SinIngesta     (no vuelve a descargar)
#   powershell -ExecutionPolicy Bypass -File ejecutar_todo.ps1 -Rapido         (verificación SIAF solo 4 años)
param([switch]$SinIngesta, [switch]$Rapido)
Set-Location $PSScriptRoot
docker compose up -d
if (-not $?) { Write-Output "No se pudo levantar Docker. ¿Está abierto Docker Desktop?"; exit 1 }
function Paso($titulo, $comando) {
    Write-Output "`n=== $titulo ==="
    docker compose exec -T recaudacion-municipal bash -lc $comando
    if ($LASTEXITCODE -ne 0) { Write-Output "!!! FALLÓ: $titulo"; exit $LASTEXITCODE }
}
if (-not $SinIngesta) { Paso "1. Job de ingesta (data/raw)" "python ingesta/job_ingesta_bronce.py" }
Paso "2. Pipeline medallón bronze -> silver -> gold" "python scripts/run_pipeline.py"
Paso "3. Dashboards" "python notebooks/dashboards/generar_dashboards.py"
$extra = ""; if ($Rapido) { $extra = "--rapido" }
Paso "4. Verificación independiente" "python tests/verificar_cifras.py $extra"
Write-Output "`nListo. Abrir notebooks/dashboards/dashboard_1_estrategico_siaf.html (y los otros 5)."
