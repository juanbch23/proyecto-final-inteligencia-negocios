# Recaudación municipal · Arquitectura medallón (SIAF + SISMEPRE + RENAMU)

Pipeline de ingesta y procesamiento en **PySpark sobre Docker**, con arquitectura **medallón**
(raw → bronze → silver → gold) y auditoría en cada capa, indicadores 3.1–3.9 por categoría
municipal A–G (**2009 hasta el año actual**) y **6 dashboards** que leen solo la capa gold.

```
 FUENTES PÚBLICAS                 JOB DE INGESTA                 MEDALLÓN (PySpark)                              CONSUMO
 MEF  SIAF Ingreso 2009–hoy  ─┐   ingesta/job_ingesta_bronce.py   bronze  copia fiel en Parquet + linaje
 MEF  SISMEPRE (7 tablas)    ─┼─► descubre → compara con lo   ─► silver  tipado, reglas, categoría A–G,  ─► gold  indicadores,  ─► 6 dashboards HTML
 INEI RENAMU 2022 (zip)      ─┘   que ya hay → descarga solo         conciliación por ubigeo                  metas, marts       (+ Parquet para Power BI)
 Catálogo de categorías (CSV)      lo nuevo → auditoría            data/audit (corridas, controles, archivos)  ·  data/quarantine (filas rechazadas)
                                   data/raw/<fuente>/
```

---

## Manual: cómo compilar y ejecutar todo

### 0. Requisitos
| Qué | Para qué |
|---|---|
| **Docker Desktop** (con WSL2 en Windows) | Corre Spark; no hace falta instalar Python ni Java en Windows |
| **8 GB de RAM** asignados a Docker (mínimo 6) | Spark usa 5 GB (`RM_SPARK_MEM` en `compose.yml`) |
| **~10 GB libres** en disco | ~7,7 GB de CSV del SIAF + Parquet |
| Internet | El job descarga los datos del MEF y del INEI |

### 1. Clonar
```powershell
git clone https://github.com/juanbch23/proyecto-final-inteligencia-negocios.git
cd proyecto-final-inteligencia-negocios
```
Los CSV originales **no** están en el repositorio (pesan ~7,7 GB y GitHub no acepta archivos de más de
100 MB). Los descarga el job de ingesta en el paso 2. Sí vienen en el repo las dos fuentes que no tienen
enlace público: `data/raw/categorias/CategoriasMunicipalidades.csv` (catálogo de categorías del curso) y
`data/raw/siaf/Ingreso_Recaudado_Diccionario.csv`.

### 2. Ejecutar todo con un comando
Con Docker Desktop abierto:
```powershell
powershell -ExecutionPolicy Bypass -File ejecutar_todo.ps1
```
El script levanta el contenedor y corre, en orden (si un paso falla, se detiene y lo dice):

| Paso | Comando dentro del contenedor | Resultado | Tiempo aprox. |
|---|---|---|---|
| 1. Ingesta | `python ingesta/job_ingesta_bronce.py` | `data/raw/<fuente>/` + `data/audit/ingesta/` | 20–40 min la 1.ª vez; luego solo baja lo que cambió |
| 2. Medallón | `python scripts/run_pipeline.py` | `data/bronze`, `data/silver`, `data/gold` | 25–40 min la 1.ª vez |
| 3. Dashboards | `python notebooks/dashboards/generar_dashboards.py` | `notebooks/dashboards/dashboard_1..6_*.html` | < 1 min |
| 4. Verificación | `python tests/verificar_cifras.py` | `data/audit/verificacion_cifras.csv` | ~10 min |

Opciones:
```powershell
ejecutar_todo.ps1 -SinIngesta     # no vuelve a descargar (usa lo que ya está en data/raw)
ejecutar_todo.ps1 -Rapido         # la verificación del SIAF revisa solo 4 años
```

### 3. Ver los dashboards
Abrir con doble clic (cualquier navegador; no requieren servidor):
```
notebooks/dashboards/dashboard_1_estrategico_siaf.html          3.1  ¿Se recauda lo que se presupuesta?
notebooks/dashboards/dashboard_2_estructura_ingreso_gasto.html  3.2–3.4  ¿Cómo se financian y en qué gastan?
notebooks/dashboards/dashboard_3_cobranza_predial.html          3.5  ¿Cuánto del predial emitido se cobra?
notebooks/dashboards/dashboard_4_capacidad_tributaria.html      3.9  ¿Qué capacidad de gestión tributaria hay?
notebooks/dashboards/dashboard_5_capacidad_cobranza.html        3.6–3.8  ¿La capacidad se asocia con la cobranza?
notebooks/dashboards/dashboard_6_calidad_datos.html             calidad de datos, auditoría e ingesta
```
Cada HTML trae sus datos dentro (y en el `.json` del mismo nombre); los filtros de año y categoría
recalculan los KPI y los gráficos.

**Power BI** (los mismos 6 dashboards, conectados a `data/gold` y `data/audit`):
```powershell
powershell -ExecutionPolicy Bypass -File powerbi\abrir_powerbi.ps1 -actualizar
```
El script escribe la carpeta del proyecto **de esa PC** en el parámetro `RutaProyecto` del modelo, abre
`powerbi/Recaudacion_Municipal.pbip` (Power BI Desktop de Microsoft Store o el instalador clásico) y
carga los datos. Sin `-actualizar` solo abre: luego pulsar **Inicio → Actualizar**. No hace falta correr
el pipeline: `data/gold` y los controles de calidad vienen en el repo.
Cada página sigue el prototipo `protoripo/Dashboards_Recaudacion_v3_9.pptx`: banner con la pregunta y el
hallazgo, botones de categoría A–G (y año en D1, D3 y D5), 5 tarjetas, 3 gráficos y 4 acciones. Los botones
recalculan tarjetas, textos y gráficos. La página 7 es el anexo de auditoría del D6 (consistencia por año,
hallazgos, cifras frente al documento y archivos del job de ingesta). Abrirlo directo con doble clic también
funciona si el proyecto está en la misma ruta que la última vez que se ejecutó el script.
Para regenerar el `.pbip` después de cambiar gold: `python powerbi/generar_powerbi.py`.

### 4. Paso a paso manual (sin el script)
```powershell
docker compose up -d
docker compose exec recaudacion-municipal bash -lc "python ingesta/job_ingesta_bronce.py"
docker compose exec recaudacion-municipal bash -lc "python scripts/run_pipeline.py"
docker compose exec recaudacion-municipal bash -lc "python notebooks/dashboards/generar_dashboards.py"
docker compose exec recaudacion-municipal bash -lc "python tests/verificar_cifras.py"
```
Corridas parciales del medallón:
```bash
python scripts/run_pipeline.py --capas silver gold                          # recalcular sin re-leer los CSV
python scripts/run_pipeline.py --capas bronze --fuentes siaf --anios 2026   # solo el año en curso
```
Jupyter (notebooks `01_bronze` … `04_auditoria` y `dashboards/D1..D6.ipynb`):
<http://localhost:8888/?token=desarrollo> · Spark UI: <http://localhost:4041>.

### 5. Actualización periódica
El año actual es **parcial** y se detecta solo (no se edita nada cuando cambia el año). Para actualizar:
```powershell
ejecutar_todo.ps1          # el job baja el Diario nuevo del SIAF y lo que haya cambiado en SISMEPRE
```
Se puede programar en Windows con `ingesta/programar_job_windows.ps1` (ver `ingesta/README_INGESTA.md`).

### 6. Comprobar que todo cuadra
`tests/verificar_cifras.py` recalcula **con pandas, desde los CSV originales y sin usar el código del
pipeline**, y lo compara con lo que muestra cada dashboard:
totales SIAF de cada año (PIA, PIM, recaudado, ejecución, n.º de entidades, % que alcanzan su PIM),
indicadores RENAMU 3.2–3.4 y prácticas por categoría, cobranza 3.5 por año y categoría (n y mediana),
terciles 3.8, cobertura de categorías y que el HTML muestre exactamente el JSON.
Última corrida: **985 de 985 controles cuadran**. Sale con código 1 si algo no cuadra y lo lista.

`tests/verificar_powerbi.py` (con el `.pbip` abierto en Power BI Desktop) consulta el modelo con DAX,
simulando **cada opción de cada filtro**, y lo compara con los JSON de los dashboards HTML.
Última corrida: **10934 de 10934 controles cuadran** (detalle en `data/audit/verificacion_powerbi.csv`).

Prueba sin datos reales (datos sintéticos, ~5 min):
```bash
docker compose exec recaudacion-municipal bash -lc "python tests/smoke_test.py"
```

---

## Estructura
```
ingesta/                     job de ingesta: descubrimiento (MEF, INEI), descarga auditada, scraping RENAMU
config/reglas.json           años, fuente SIAF por año, regla de categoría, umbrales, preguntas, cifras de referencia
src/recaudacion/
  config.py esquemas.py      rutas, años automáticos, columnas esperadas
  bronze.py                  CSV → Parquet fiel + linaje + cuarentena
  silver.py                  tipado, reglas de negocio, categoría A–G, dimensión municipalidad
  categorias_csv.py          emparejamiento por nombre del catálogo de categorías (CSV)
  gold.py                    indicadores 3.1–3.9, metas A/C/P, semáforo, marts, controles
  audit.py                   registro de auditoría (corridas, controles, archivos)
  dash_datos.py              lectura de gold para los dashboards (tablas y columnas fijas)
scripts/run_pipeline.py      ejecuta las capas
notebooks/                   01_bronze … 04_auditoria · dashboards/ (generar_dashboards.py, HTML, D1–D6.ipynb)
tests/                       verificar_cifras.py (verificación independiente) · verificar_powerbi.py · smoke_test.py
powerbi/                     Recaudacion_Municipal.pbip (6 dashboards + anexo) · abrir_powerbi.ps1 · generar_powerbi.py
docs/                        DECISIONES.md (qué se corrigió y reglas) · AUDITORIA.md
compose.yml · ejecutar_todo.ps1
data/{raw,bronze,silver,gold,audit,quarantine}
```

## Auditoría (todo en Parquet, `data/audit/<tabla>/run_id=<corrida>/`)
| Tabla | Quién la escribe | Una fila por… | Qué guarda |
|---|---|---|---|
| `ingesta_ejecuciones` | job de ingesta | corrida del job | inicio, fin, segundos, archivos descubiertos / descargados / actualizados / sin cambios, errores, GB, resultado |
| `ingesta_carga` | job de ingesta | archivo | fuente, URL, método (scraping / sondeo), estado, bytes, filas, **segundos**, MB/s, SHA-256, fecha del servidor, error |
| `ejecuciones` | pipeline | corrida del pipeline | usuario, versiones, hash de `reglas.json` |
| `pipeline_runs` | pipeline | etapa bronze/silver/gold | filas que entran, salen y se rechazan, duración, estado, error |
| `dq_checks` | pipeline | control de calidad | observado vs esperado, OK / INFO / ALERTA / ERROR |
| `file_manifest` | pipeline | archivo leído | tamaño, SHA-256, separador, codificación, columnas |

El job escribe primero en CSV fila por fila (`data/audit/ingesta/*.csv`: si una corrida se corta, lo ya
auditado no se pierde) y al terminar publica lo mismo en Parquet (`ingesta/auditoria_parquet.py`).
Se consulta con `audit.leer("<tabla>")`, en `notebooks/04_auditoria.ipynb`, en el Dashboard 6 o desde Power BI.
Además, `data/audit/verificacion_cifras.csv` guarda la verificación independiente de los dashboards.

## Tablas gold principales
`dim_municipalidad`, `dim_categoria`, `dim_indicador`, `dim_anio` · `fact_siaf_muni_anio` ·
`fact_indicador_muni` (tabla larga: indicador, año, ubigeo, categoría, valor, numerador, denominador,
meta, semáforo) · `fact_indicador_resumen` (A, C, P, n, latencia por categoría) · `fact_capacidad_muni` ·
`fact_cobranza_capacidad_muni` · `mart_siaf_serie`, `mart_composicion`, `mart_practicas_capacidad`,
`mart_cobranza_capacidad`, `mart_correlacion_capacidad` · `controles_documento`.

## Reglas principales (detalle en `docs/DECISIONES.md`)
- **SIAF:** NIVEL_GOBIERNO = M sin mancomunidades; 2025 y 2026 con el archivo Diario.
- **Categoría A–G:** SISMEPRE ≥ 2024 → catálogo de categorías CSV emparejado por nombre → SISMEPRE 2019–2023 → SIN.
  Donde hay las dos fuentes coinciden en 99,7 %.
- **SISMEPRE predial:** emisión = mes 13 del 3A; recaudación = suma de los 12 meses del 3B (mes 13 si no
  están los 12). Las aplicaciones 2017–2019 (formulario 0) traen emisión y recaudación en una sola fila.
- **3.8:** terciles reales del índice 3.9 (3 grupos de igual tamaño).
- **Metas:** A = mediana de la categoría, P = percentil 75 (25 si menor es mejor), C = A + ½(P − A).

## Si algo falla
1. `docker compose ps`: el contenedor debe estar `running`. Si Spark se queda sin memoria, sube la RAM
   de Docker o baja `RM_SPARK_MEM` en `compose.yml`.
2. Ingesta: `data/audit/ingesta/` tiene una fila por archivo con estado (`DESCARGADO`, `ACTUALIZADO`,
   `SIN_CAMBIOS`, `ERROR`). Volver a correr el job reintenta solo lo que falló.
3. Calidad: Dashboard 6 o `notebooks/04_auditoria.ipynb`, filtrar `ALERTA` y `ERROR`.
4. Cifras: `data/audit/verificacion_cifras.csv` muestra cada control con el valor independiente y el del dashboard.
