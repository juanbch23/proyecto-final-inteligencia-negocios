# Qué se cambió en el proyecto y por qué no cuadraba

Resumen para el equipo (02-12-2026). El código original quedó respaldado en
`respaldo_codigo_original_2026-12-02/` (fuera del repo) y el corregido está en
<https://github.com/juanbch23/proyecto-final-inteligencia-negocios>.

## 1. En pocas palabras

- **La base estaba bien pensada.** El pipeline medallón (bronze → silver → gold), el registro de
  auditoría (`pipeline_runs`, `dq_checks`, `file_manifest`, `ejecuciones`) y las metas A/C/P por
  categoría se mantuvieron.
- **Lo que no cuadraba eran sobre todo los dashboards.** Los scripts que los armaban no leían gold de
  forma fija: buscaban las columnas por nombres que *adivinaban* y, si no las encontraban, dibujaban
  **datos de respaldo inventados** (números aleatorios o copiados del PowerPoint). Por eso un dashboard
  podía mostrar cifras que no salían del pipeline sin que nadie se diera cuenta.
- **Faltaba lo que pidió el profesor:** el job de ingesta (scraping y descarga controlada), la
  auditoría de carga (cuánto demora cada archivo) y los años desde 2009.
- **Algunas reglas de cálculo tenían errores**, como la categoría, la recaudación SISMEPRE de 2024 en
  adelante y los terciles de 3.8. Además, varias cifras del documento no se pueden reproducir con los datos.

## 2. Por qué no cuadraba: error por error

| # | Lo que se veía | Causa real | Cómo se debió hacer | Cómo se solucionó |
|---|---|---|---|---|
| 1 | D3–D6 con cifras raras (p. ej. 0,5 % en vez de 47 %, n = 959 en A), KPI fijos, filtros que no hacían nada | `armar_dashboard_X_html.py` buscaba columnas como `codigo_indicador` o `indicador`, pero en gold la columna se llama **`indicador_id`**. Al no filtrar, **mezclaba los 16 indicadores** | Leer gold con nombres de tabla y columna **fijos**; si algo falta, que el script **falle**, nunca que invente | `src/recaudacion/dash_datos.py` (lectura fija de gold) + `notebooks/dashboards/generar_dashboards.py` (6 dashboards nuevos) |
| 2 | Dashboards que "funcionaban" aunque gold no existiera | Funciones `_respaldo_*` con `np.random.default_rng(...)` y valores copiados del PowerPoint (`43.23e9`, etc.). `notebooks/dashboards_py` tenía todos los valores escritos a mano | Un dashboard **nunca** debe tener datos de respaldo: si no hay datos, debe dar error | Se eliminaron. Los scripts viejos quedaron en `_antiguos_no_usar/` (no se suben) |
| 3 | D2 no mostraba los indicadores 3.2–3.4 | El script de D2 armaba la composición del SIAF (y su respaldo sintético), no leía los indicadores RENAMU de `fact_indicador_resumen` | D2 = indicadores 3.2–3.4 por categoría (mediana A, meta C, potencial P) + composición | D2 nuevo con 3.2, 3.2b, 3.3, 3.3b, 3.3c, 3.3d, 3.4 y 3.4b por categoría |
| 4 | Solo 1.437 de 1.874 municipalidades con categoría (F = 336, G = 356) | La categoría salía **solo de SISMEPRE**, que solo trae municipalidades con meta predial | Completar con el **catálogo de categorías CSV** (`CategoriasMunicipalidades.csv`) | `src/recaudacion/categorias_csv.py`: emparejamiento por nombre (exacto, parcial y, para homónimos, por posición). Orden: SISMEPRE ≥ 2024 → CSV → SISMEPRE 2019–2023 → SIN. Resultado: **1.828** (F = 490, G = 592). Donde están las dos fuentes, coinciden en **99,7 %** |
| 5 | Recaudación predial de 2024+ muy baja | En 2024 el "mes 13" de SISMEPRE suma S/ 1.183 M, pero los meses 1–12 suman S/ 1.972 M | Usar la **suma de los 12 meses** del formulario 3B cuando existen | Recaudación = suma de 12 meses (o los que haya en el año en curso); mes 13 solo si no hay meses. Emisión = mes 13 del 3A |
| 6 | Faltaban años 2011–2019 de SISMEPRE | Las aplicaciones 2017–2019 usan `FORMULARIO_ID = 0` (esquema antiguo): no cruzan con el catálogo de formularios y se **descartaban 10.171 filas** | Revisar por qué no cruzan antes de descartarlas | Esas filas traen emisión y recaudación en una sola fila; se usan como 3A y 3B |
| 7 | 3.8 "terciles" que no eran terciles | `nivel` usaba **cortes fijos** (índice ≤ 0,30 bajo, ≤ 0,60 medio) → grupos de tamaños muy distintos | Terciles = **3 grupos del mismo tamaño** ordenando por el índice 3.9 | `ntile(3)` por (índice, ubigeo), en cada categoría y en A–E juntas. Nueva tabla `fact_cobranza_capacidad_muni` |
| 8 | Alertas de calidad que siempre salían | `config/reglas.json` tenía como "esperado" cifras del documento (466, 1.799, 0,422…) que **no salen de los datos** | Un control debe comparar contra algo **reproducible** | Pasaron a `referencia_documento` (se muestran en D6 al lado de la cifra real); `esperado` solo queda donde es exacto (1.874 municipalidades RENAMU) |
| 9 | Una municipalidad de 2014 con recaudado = PIM marcada como "no alcanza" | Sumas en coma flotante: 1.459.291,9999… < 1.459.292 | Redondear montos en soles a céntimos | `round(..., 2)` en silver y gold |
| 10 | 2025 con el archivo Mensual | – | El profesor dijo (clase 3) que el **Diario** es el que está al día | 2025 y 2026 usan el Diario |

## 3. Lo que faltaba (lo que pidió el profesor)

> "Tienen que hacer una rutina para hacer scraping de esas tres páginas y descargar los archivos… tiene
> que tener su tabla de auditoría… tienen que saber cuánto tiempo están demorando por archivo… descarga
> controlada." *(segundo video, min 9)*

| Faltaba | Ahora |
|---|---|
| Job de ingesta (los CSV se copiaban a mano) | `ingesta/job_ingesta_bronce.py`: scraping del portal (RENAMU), sondeo del servidor del MEF (SIAF y SISMEPRE), descarga **solo de lo nuevo o cambiado**, reintentos y TLS verificado |
| Auditoría de carga | `data/audit/ingesta_carga` (una fila por archivo: URL, estado, bytes, filas, **segundos**, MB/s, SHA-256) e `ingesta_ejecuciones` (una por corrida), en **Parquet** como el resto de la auditoría |
| Años 2009–2019 | 2009 hasta el año actual, **automático**: el año en curso se marca como parcial sin editar nada |
| Un solo comando | `ejecutar_todo.ps1`: ingesta → bronze → silver → gold → dashboards → verificación |
| Comprobar que los números son correctos | `tests/verificar_cifras.py`: recalcula con pandas **desde los CSV originales, sin usar el código del pipeline**, y lo compara con lo que muestra cada dashboard |

## 4. Otros arreglos técnicos

- **Docker:** `compose.yml` con `PYTHONPATH` (sin eso, `python script.py` no encontraba PySpark) y
  `TZ=America/Lima`. Antes el contenedor registraba la auditoría en UTC, 5 horas adelantada; las
  corridas anteriores se corrigieron.
- **Carpetas de datos:** `data/raw/{siaf,sismepre,renamu,categorias}`, con los nombres que usa el job.
  Las carpetas viejas (`dataSIAF`, `dataREANMU`…) se siguen reconociendo.
- **RENAMU:** bronze extrae solo el CSV del zip (antes el CSV estaba suelto, copiado a mano).
- **Certificado del INEI:** su servidor no envía un certificado intermedio y la descarga fallaba dentro
  de Docker. Se agregó `ingesta/certificados_intermedios.pem`; **no** se desactivó la verificación SSL.
- **`tests/smoke_test.py`:** ahora fija los años sintéticos (2020+) con `RM_ANIO_INICIO`.

## 5. Cifras del documento que hay que actualizar

Las del documento se calcularon fuera del pipeline y no se pueden reproducir con ninguna regla
documentada. Hay que reemplazarlas por las del pipeline (Dashboard 6, tabla "Cifras frente al documento"):

| Cifra | Documento | Pipeline (correcta) |
|---|---|---|
| Municipalidades con categoría A–G | 1.799 | **1.828** |
| Categoría E / F / G | 378 / 485 / 569 | **379 / 490 / 592** |
| 3.5 en 2021: n / mediana | 466 / 48,3 % | **523 / 46,7 %** |
| 3.6 en 2021: n / mediana | 611 / 3,9 % | **614 / 4,1 %** |
| 3.7 en 2021: n / mediana | 528 / S/ 99.681 | **538 / S/ 100.963** |
| 3.8 en 2021: bajo / medio / alto | 42,2 / 45,4 / 53,0 % | **50,2 / 41,4 / 51,0 %** (terciles reales) |
| 3.8 en 2021: correlación (Spearman) | 0,05 | **0,02** |
| SIAF 2025: PIA / PIM / recaudado | 28.440 / 43.230 / 46.170 M | 28.435 / 43.221 / 46.161 M |

Sin cambios: 1.874 municipalidades RENAMU, A = 74, B = 122, C = 42, D = 129, ejecución 2025 = 106,8 %,
2022 = 98,9 %, 406 entidades con cuestionario SISMEPRE.

## 6. Cómo se comprobó que ahora sí cuadra

- `tests/verificar_cifras.py`: **985 de 985 controles cuadran**. Cubre los totales del SIAF año por
  año (2009–2026), los indicadores RENAMU y prácticas por categoría, la cobranza 3.5 por año y
  categoría, los terciles 3.8, la cobertura de categorías, y que cada HTML muestre exactamente su JSON.
- Los 6 dashboards se probaron en **las 670 combinaciones de filtros**: sin errores ni valores vacíos.
- El job de ingesta y el pipeline corren completos **dentro de Docker**. El `smoke_test` con datos
  sintéticos también pasa.

## 7. Lección para lo que sigue

1. **Nunca datos de respaldo en un dashboard.** Si falta una tabla, el script debe fallar.
2. **Nombres de columnas fijos**, no buscados por "pistas".
3. **Si una fila no cruza, investigar por qué antes de descartarla** (caso del formulario 0).
4. **Los controles comparan contra algo reproducible**, no contra cifras de una presentación.
5. **Una verificación independiente** (otro cálculo, otra herramienta) es la prueba de que "cuadra".

**Power BI:** listo en `powerbi/Recaudacion_Municipal.pbip` (6 páginas, mismos indicadores que los HTML).
Se abre con `powerbibrir_powerbi.ps1 -actualizar`, que pone la ruta de cada PC automáticamente.
`tests/verificar_powerbi.py` comprueba con DAX todas las opciones de los filtros: 10934 de 10934 cuadran.
