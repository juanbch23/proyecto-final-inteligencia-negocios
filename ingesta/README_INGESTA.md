# Job de ingesta a la capa bronce

Es lo que pidió el profesor (video 2, [00:08:11–00:09:41]): *"tiene que estar automatizado, tendrán que hacer un job de scraping para descargar esos archivos y colocarlos constantemente en la capa bronce… tienen que tener sus auditorías de carga, saber cuánto tiempo demoran por archivo, hacer toda su descarga controlada"*.

## Cómo se ejecuta

```powershell
cd ingesta
python job_ingesta_bronce.py                        # todas las fuentes
python job_ingesta_bronce.py --fuentes renamu       # solo una o varias: siaf | sismepre | renamu
python job_ingesta_bronce.py --solo-descubrir       # muestra qué encontraría, sin descargar
powershell -ExecutionPolicy Bypass -File programar_job_windows.ps1   # que corra solo cada día 02:00
```

Solo usa la librería estándar de Python (no hay que instalar nada), así que corre igual en Windows o dentro del contenedor Docker de PySpark.

## Archivos

| Archivo | Para qué sirve |
|---|---|
| `job_ingesta_bronce.py` | **Programa principal (el job).** Orquesta: descubrir → descargar → verificar manuales → auditar. Devuelve código 1 si algo falló |
| `configuracion_fuentes.py` | Páginas, servidores, años y tablas de cada fuente. Si algo cambia, se toca solo aquí |
| `scraping_renamu.py` | **Scraping:** lee el HTML de la página del RENAMU, extrae todos los `<a href>` y se queda con la base (.zip) y el diccionario (.pdf) |
| `descubrimiento_mef.py` | Descubre los archivos del SIAF (prueba cada año y variante) y de SISMEPRE (7 tablas) en el servidor de archivos del MEF |
| `descarga_auditada.py` | Descarga controlada y escritura de la tabla de auditoría |
| `programar_job_windows.ps1` | Registra el job en el Programador de tareas de Windows |

## Cómo se descubre cada fuente

| Fuente | Método (`metodo_obtencion`) | Detalle |
|---|---|---|
| RENAMU 2022 (INEI) | `scraping_html` | Página del Portal Nacional de Datos Abiertos → enlaces a `inei.gob.pe/.../RENAMU/DATA/2022.zip` y `.../DICCIONARIO/2022/Diccionario.pdf` |
| SIAF ingresos (MEF) | `sondeo_servidor` | Prueba `{año}-Ingreso.csv`, `-Mensual.csv` y `-Diario.csv` desde 2009 hasta el año actual + 1. Si el MEF publica 2027, lo encuentra solo |
| SISMEPRE (MEF) | `sondeo_servidor` | Prueba las 7 tablas `rentas_*.csv` del dataset |
| Diccionario SIAF, CSV de categorías | `manual` | No tienen link público: el job solo verifica que estén y los audita |

**¿Por qué el MEF no se scrapea por HTML?** Su portal es una aplicación JavaScript: el HTML llega sin ningún enlace (se comprobó) y los links se piden después a una API interna. Los botones "Descargar" apuntan al servidor público `fs.datosabiertos.mef.gob.pe/datastorefiles/`, y ahí es donde el job pregunta (petición HEAD, sin descargar) qué archivos existen.

## Descarga controlada

- **No vuelve a bajar lo que no cambió:** si el archivo local pesa igual que en el servidor → `SIN_CAMBIOS`.
- **Si el servidor tiene otra versión** (otro tamaño) → la baja y la reemplaza → `ACTUALIZADO`.
- Baja primero a un archivo `.part` y solo al terminar reemplaza al original: nunca deja un archivo a medias.
- Verifica que los bytes bajados sean los que anunció el servidor.
- 3 reintentos con espera creciente.
- Calcula la huella **sha256** y cuenta las **filas** (dentro del .zip también).
- Omite `2024-Ingreso-Mensual.csv` porque es copia de `2024-Ingreso.csv` (mismo tamaño).

## Tablas de auditoría (`data/audit/ingesta/`)

**`auditoria_carga.csv`**, una fila por archivo y corrida:

| Columna | Significado |
|---|---|
| `id_ejecucion` | Corrida del job (fecha_hora) |
| `fecha_hora` | Cuándo se registró |
| `fuente`, `archivo` | Qué archivo |
| `metodo_obtencion` | `scraping_html` / `sondeo_servidor` / `manual` |
| `pagina_origen`, `url` | Página del dataset y link real de descarga |
| `estado` | `DESCARGADO`, `ACTUALIZADO`, `SIN_CAMBIOS`, `MANUAL_VERIFICADO`, `MANUAL_FALTANTE`, `ERROR` |
| `bytes`, `filas` | Tamaño y filas de datos (sin encabezado) |
| `segundos`, `mb_por_segundo` | Tiempo de descarga por archivo |
| `sha256` | Huella para comprobar que el archivo no se alteró |
| `ultima_modificacion_servidor` | Fecha que informa el servidor |
| `detalle` | Motivo del error, número de reintento u origen manual |

**`auditoria_ejecuciones.csv`**, una fila por corrida: inicio, fin, segundos, archivos descubiertos, descargados, actualizados, sin cambios, manuales, errores, GB bajados y resultado (`OK` / `CON_ERRORES` / `SOLO_DESCUBRIMIENTO`).

**`logs/job_<id>.log`**: el paso a paso de cada corrida.

`historico/auditoria_carga_v1_script_anterior.csv` es la auditoría de la primera descarga del 21-nov-2026, hecha con un script anterior más simple.
