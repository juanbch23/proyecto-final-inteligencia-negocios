# Registro de auditoría

Todo lo que corre el pipeline deja huella en `data/audit/` (Parquet; **solo se agrega, nunca se sobrescribe**).
Se lee con `recaudacion.audit.leer("<tabla>")`, con el notebook `04_auditoria` y con el Dashboard 6.

| Tabla | Una fila por… | Para qué sirve |
|---|---|---|
| `ejecuciones` | corrida (`run_id`) | Quién, cuándo, en qué máquina; versión de Spark/Python; **SHA-256 de `config/reglas.json`**; commit de git. Reproducibilidad. |
| `pipeline_runs` | etapa de cada corrida | Capa, objeto, fuente, `filas_in`, `filas_excluidas` (por regla de negocio), `filas_rechazadas` (inválidas), `filas_out`, duración, estado y error. |
| `dq_checks` | control de calidad | Observado vs esperado con tolerancia; estado `OK / ALERTA / ERROR / INFO`; severidad `info / warn / error`. |
| `file_manifest` | archivo fuente | Tamaño, **SHA-256**, separador, codificación, BOM, nº de columnas y líneas de datos. Si el hash cambia entre corridas, el insumo cambió. |

## Linaje fila a fila
- Bronze: `_archivo`, `_run_id`, `_ingest_ts`, `_corrupt_record` (fila mal formada).
- Silver y Gold: `_run_id`, `_proc_ts`. Con el `run_id` se llega a la fila de `ejecuciones` y de ahí al código y a las reglas usadas.

## Conciliaciones automáticas
1. **Bronze:** filas del Parquet = líneas de datos del CSV (conteo independiente de Spark).
2. **Silver SIAF (por año):** `filas leídas = ok + excluidas + rechazadas`, y la suma de `MONTO_RECAUDADO` y `MONTO_PIM` es idéntica antes y después de agregar (tolerancia S/ 1).
3. **Silver RENAMU:** cuadre `C96 = C96_1+C96_2+C96_3+C96_4` y `C97 = C97_1+C97_2+C97_3`; ubigeo único; `C96, C97 > 0`.
4. **Gold:** llave `indicador+año+ubigeo+entidad` única; el semáforo suma 100 %.
5. **Cifras de control del documento** (`gold/controles_documento`): 1.874 municipalidades, 1.799 con categoría, ejecución 2025 = 106,8 %, 3.5 → 466 y 48,3 %, 3.6 → 611, 3,9 % y 13,0 %, etc. Si usas los mismos archivos del documento, todas deben salir `OK`.

## Cuarentena
`data/quarantine/` guarda las filas **rechazadas** (ubigeo inválido, monto no numérico, mes inválido, fila mal formada…) con su `motivo`. Lo **excluido por regla** (no municipal, mancomunidad, estadística todo cero, aplicación antigua) no se guarda: solo se cuenta, porque no es un error.

## Severidades
- `error`: algo está roto (no concilia, falta una columna requerida, llave duplicada). No publiques resultados.
- `warn`: diferencia que hay que mirar (cifra de control distinta, filas mal formadas, % de rechazo > 0,1 %).
- `info`: cifra registrada para trazabilidad (p. ej. cuántos negativos tiene el recaudado).

El pipeline **no se detiene** ante un `error` de calidad (para que veas todos los problemas de una vez); una excepción de código sí detiene la etapa y queda registrada con su traza.
