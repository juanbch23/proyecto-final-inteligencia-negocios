"""JOB DE INGESTA A LA CAPA BRONCE (examen final – municipalidades del Perú).

Qué hace, en orden:
  1. DESCUBRE los archivos de cada fuente:
       - RENAMU (INEI): scraping del HTML de su página en el Portal Nacional de Datos Abiertos.
       - SIAF y SISMEPRE (MEF): sondeo del servidor de archivos del MEF (años y tablas).
  2. DESCARGA de forma controlada cada archivo a data/raw/<fuente>/ (si no cambió, no lo baja):
       archivo temporal .part, reintentos, verificación de tamaño, huella sha256.
  3. VERIFICA las fuentes manuales (diccionario SIAF y CSV de categorías del profesor).
  4. AUDITA todo:
       - data/audit/ingesta/auditoria_carga.csv       una fila por archivo
       - data/audit/ingesta/auditoria_ejecuciones.csv una fila por corrida del job
       - data/audit/ingesta/logs/job_<fecha>.log      el detalle de la corrida

Uso:
  python job_ingesta_bronce.py                       todas las fuentes
  python job_ingesta_bronce.py --fuentes siaf renamu solo algunas (siaf | sismepre | renamu)
  python job_ingesta_bronce.py --solo-descubrir      muestra qué encontraría, sin descargar

Código de salida: 0 si todo salió bien, 1 si hubo algún ERROR o falta una fuente manual
(sirve para que el programador de tareas marque la corrida como fallida).
"""
import argparse
import csv
import os
import sys
import time
from collections import Counter
from datetime import datetime

import configuracion_fuentes as cfg
from descarga_auditada import (ahora, descargar_archivo, registrar_en_auditoria,
                               verificar_fuente_manual)
from descubrimiento_mef import descubrir_archivos_siaf, descubrir_archivos_sismepre
from scraping_renamu import descubrir_archivos_renamu

DESCUBRIDORES = {
    "siaf": descubrir_archivos_siaf,
    "sismepre": descubrir_archivos_sismepre,
    "renamu": descubrir_archivos_renamu,
}
COLUMNAS_EJECUCIONES = ["id_ejecucion", "inicio", "fin", "segundos", "fuentes", "archivos_descubiertos",
                        "descargados", "actualizados", "sin_cambios", "manuales_ok", "errores",
                        "gb_descargados", "resultado"]


def crear_log(id_ejecucion):
    os.makedirs(cfg.CARPETA_LOGS, exist_ok=True)
    archivo = open(os.path.join(cfg.CARPETA_LOGS, f"job_{id_ejecucion}.log"), "a", encoding="utf-8")

    def log(mensaje):
        linea = f"{datetime.now():%H:%M:%S} {mensaje}"
        print(linea, flush=True)
        archivo.write(linea + "\n")
        archivo.flush()
    return log, archivo


def registrar_ejecucion(fila):
    es_nuevo = not os.path.exists(cfg.ARCHIVO_AUDITORIA_EJECUCIONES)
    with open(cfg.ARCHIVO_AUDITORIA_EJECUCIONES, "a", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUMNAS_EJECUCIONES)
        if es_nuevo:
            escritor.writeheader()
        escritor.writerow(fila)


def main():
    parser = argparse.ArgumentParser(description="Job de ingesta a la capa bronce")
    parser.add_argument("--fuentes", nargs="+", choices=list(DESCUBRIDORES), default=list(DESCUBRIDORES))
    parser.add_argument("--solo-descubrir", action="store_true", help="no descarga, solo lista")
    args = parser.parse_args()

    id_ejecucion = datetime.now().strftime("%Y%m%d_%H%M%S")
    inicio_iso, inicio = ahora(), time.time()
    log, archivo_log = crear_log(id_ejecucion)
    log(f"=== JOB INGESTA BRONCE {id_ejecucion} | fuentes: {', '.join(args.fuentes)} ===")

    estados, descubiertos, bytes_bajados = Counter(), 0, 0

    for fuente in args.fuentes:
        log(f"[{fuente.upper()}] 1) Descubriendo archivos…")
        try:
            recursos = DESCUBRIDORES[fuente](log)
        except Exception as e:  # noqa: BLE001
            log(f"[{fuente.upper()}] ERROR al descubrir: {e}")
            registrar_en_auditoria({"id_ejecucion": id_ejecucion, "fecha_hora": ahora(), "fuente": fuente,
                                    "estado": "ERROR", "detalle": f"descubrimiento: {str(e)[:250]}"})
            estados["ERROR"] += 1
            continue
        descubiertos += len(recursos)
        log(f"[{fuente.upper()}] {len(recursos)} archivo(s) descubierto(s)")
        if args.solo_descubrir:
            continue

        log(f"[{fuente.upper()}] 2) Descargando…")
        for recurso in recursos:
            if recurso.get("no_encontrado"):
                registrar_en_auditoria({**{k: recurso[k] for k in ("fuente", "archivo", "url",
                                        "metodo_obtencion", "pagina_origen")},
                                        "id_ejecucion": id_ejecucion, "fecha_hora": ahora(),
                                        "estado": "ERROR", "detalle": "no existe en el servidor (404)"})
                estados["ERROR"] += 1
                continue
            estado = descargar_archivo(id_ejecucion, recurso, log)
            estados[estado] += 1
            if estado in ("DESCARGADO", "ACTUALIZADO"):
                bytes_bajados += recurso.get("bytes_servidor", 0)

    if not args.solo_descubrir:
        log("[MANUALES] 3) Verificando fuentes manuales…")
        for manual in cfg.FUENTES_MANUALES:
            estados[verificar_fuente_manual(id_ejecucion, manual, log)] += 1

    hubo_fallas = estados["ERROR"] > 0 or estados["MANUAL_FALTANTE"] > 0
    resultado = "SOLO_DESCUBRIMIENTO" if args.solo_descubrir else ("CON_ERRORES" if hubo_fallas else "OK")
    segundos = round(time.time() - inicio, 1)
    registrar_ejecucion({
        "id_ejecucion": id_ejecucion, "inicio": inicio_iso, "fin": ahora(), "segundos": segundos,
        "fuentes": " ".join(args.fuentes), "archivos_descubiertos": descubiertos,
        "descargados": estados["DESCARGADO"], "actualizados": estados["ACTUALIZADO"],
        "sin_cambios": estados["SIN_CAMBIOS"], "manuales_ok": estados["MANUAL_VERIFICADO"],
        "errores": estados["ERROR"] + estados["MANUAL_FALTANTE"],
        "gb_descargados": round(bytes_bajados / 1e9, 3), "resultado": resultado,
    })
    log(f"=== FIN {resultado} en {segundos} s | descubiertos {descubiertos} | "
        + ", ".join(f"{k.lower()} {v}" for k, v in sorted(estados.items())) + " ===")
    try:  # misma auditoría en Parquet (data/audit/ingesta_carga, data/audit/ingesta_ejecuciones)
        from auditoria_parquet import publicar
        log(f"Auditoría publicada en Parquet: {publicar([id_ejecucion])}")
    except Exception as e:  # noqa: BLE001  (sin pandas/pyarrow queda solo el CSV)
        log(f"AVISO: no se pudo publicar la auditoría en Parquet ({e}); queda en CSV")
    archivo_log.close()
    return 1 if hubo_fallas else 0


if __name__ == "__main__":
    sys.exit(main())
