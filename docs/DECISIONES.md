# Decisiones de diseño (versión corregida, 02-12-2026)

## Qué se corrigió y por qué

| Problema encontrado | Causa | Corrección |
|---|---|---|
| Los dashboards 3–6 mostraban cifras que no cuadraban (0,5 % en vez de 47 %, n = 959 en A, KPI fijos, selectores que no hacían nada) | Los scripts `armar_dashboard_X_html.py` **adivinaban** columnas (buscaban `indicador` y la columna se llama `indicador_id`, así que mezclaban los 16 indicadores) y, si no encontraban una tabla, dibujaban **datos de respaldo escritos a mano o aleatorios** | Nuevo `notebooks/dashboards/generar_dashboards.py` + `src/recaudacion/dash_datos.py`: tablas y columnas fijas de gold, sin respaldo. Si falta una tabla, falla |
| Solo 1.437 de 1.874 municipalidades con categoría (F = 336, G = 356) | Solo se usaba la categoría de SISMEPRE (solo trae municipalidades con meta predial) | Se completa con el catálogo de categorías CSV (`CategoriasMunicipalidades.csv`) emparejado por nombre (`src/recaudacion/categorias_csv.py`) |
| No había job de ingesta (los CSV se copiaban a mano) | – | `ingesta/job_ingesta_bronce.py`: scraping (RENAMU), sondeo del servidor del MEF (SIAF, SISMEPRE), descarga controlada y auditoría por archivo |
| Solo 2020–2026 | – | 2009 hasta el año actual (lo pidió el profesor) |
| 3.8 con cortes fijos y no terciles | `nivel` usaba umbrales 0,30 / 0,60 | Terciles reales del índice 3.9 (3 grupos de igual tamaño), por categoría y en A–E |
| Recaudación SISMEPRE de 2024+ subestimada | El mes 13 de 2024 suma S/ 1.183 M y los meses 1–12 S/ 1.972 M | Recaudación = suma de los 12 meses si existen (o año en curso); si no, mes 13 |
| 2025 con archivo Mensual | – | 2025 y 2026 usan el **Diario** (lo dijo el profesor en la clase 3: es el que está al día) |

## Reglas vigentes

1. **Años:** 2009 hasta el año actual (automático). El año actual es **parcial** y se marca solo; cada día el job baja el Diario nuevo, así que el mes siguiente aparece sin tocar nada.
2. **SIAF:** NIVEL_GOBIERNO = M sin mancomunidades; 2025 y 2026 = archivo Diario. 3.1 = recaudado / PIM con todas las genéricas (3.1b sin las genéricas 8 y 9).
3. **Categoría A–G** (por SEC_EJEC), en este orden:
   1. SISMEPRE `rentas_entidad_estado.CLASIFICACION`, aplicación más reciente **≥ 2024** (esquema vigente).
   2. Catálogo de categorías CSV (solo trae nombre): emparejado con el nombre del SIAF → nombre exacto normalizado (M. D./M. P., tildes, abreviaturas STGO./STA./MRC., números), luego nombre parcial, y los homónimos (SANTA ROSA ×10) por **posición** (el archivo está en bloques ordenados por ubigeo). Se descartan los que dos filas reclaman a la vez.
   3. SISMEPRE 2019–2023 (entidades que ya no reportan).
   4. SIN.
   Validación: donde hay SISMEPRE y CSV a la vez, coinciden en ~99,7 % (`dq_checks: csv_vs_sismepre_misma_categoria`).
4. **SISMEPRE predial:** formulario 3A (emisión, mes 13) y 3B (recaudación). Si una estadística está en varias aplicaciones se usa la más reciente. Filas con todos los montos en 0 = no reportó. 3.5 válido si cobranza ≤ 150 % (lo demás es emisión mal reportada).
5. **RENAMU:** solo existe 2022 (finanzas 2021, personal al 31-12-2021). 3.2–3.4 se publican con año 2021 y 3.9 con 2022; no se replican por año.
6. **Metas:** A = mediana de la categoría; P = percentil 75 (25 si menor es mejor); C = A + ½ (P − A). Siempre se compara **dentro de la misma categoría**.

## Sobre las cifras del documento del equipo

Algunas cifras del documento (n = 466 en 3.5 2021, 1.799 con categoría, terciles 42,2 / 45,4 / 53,0 %) se calcularon fuera del pipeline y **no se pueden reproducir** desde los datos con ninguna regla documentada. Por eso ya no son "esperados" en `config/reglas.json`: quedan como `referencia_documento` y el Dashboard 6 las muestra al lado de la cifra del pipeline.

La comprobación real es `tests/verificar_cifras.py`: recalcula con **pandas, desde los CSV originales y sin el código del pipeline**, los totales del SIAF de cada año, los indicadores RENAMU, las prácticas, la cobranza 3.5 por año y categoría, los terciles 3.8 y la cobertura de categorías, y los compara con lo que muestra cada dashboard. **El documento debe actualizarse con las cifras del pipeline.**
