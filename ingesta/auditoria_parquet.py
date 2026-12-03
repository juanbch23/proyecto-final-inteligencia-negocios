"""Publica la auditoría del job de ingesta en Parquet, con el mismo formato que el resto de data/audit.

El job escribe primero en CSV, fila por fila (auditoria_carga.csv, auditoria_ejecuciones.csv). Así, si una
corrida se corta a la mitad, lo ya auditado no se pierde. Al terminar cada corrida, este módulo vuelca
esas filas a Parquet, particionadas por corrida, igual que pipeline_runs, dq_checks, file_manifest y ejecuciones:

  data/audit/ingesta_carga/run_id=<id_ejecucion>/part-0.parquet        una fila por archivo
  data/audit/ingesta_ejecuciones/run_id=<id_ejecucion>/part-0.parquet  una fila por corrida del job

Se leen con src/recaudacion/audit.leer("ingesta_carga") / leer("ingesta_ejecuciones"), desde el notebook
04_auditoria, el Dashboard 6 o Power BI (carpeta Parquet). Es idempotente: cada corrida reescribe solo su partición.
"""
import os
import shutil

import configuracion_fuentes as cfg

TIPOS_CARGA = {"bytes": "Int64", "filas": "Int64", "segundos": "float64", "mb_por_segundo": "float64"}
TIPOS_EJECUCIONES = {"segundos": "float64", "archivos_descubiertos": "Int64", "descargados": "Int64",
                     "actualizados": "Int64", "sin_cambios": "Int64", "manuales_ok": "Int64",
                     "errores": "Int64", "gb_descargados": "float64"}
FECHAS = ("fecha_hora", "inicio", "fin")


def _tabla(pd, archivo_csv, tipos):
    if not os.path.exists(archivo_csv):
        return None
    df = pd.read_csv(archivo_csv, dtype=str, keep_default_na=False)
    for c, t in tipos.items():
        if c in df.columns:
            df[c] = pd.to_numeric(df[c].replace("", None), errors="coerce").astype(t)
    for c in FECHAS:
        if c in df.columns:
            df[c] = pd.to_datetime(df[c].replace("", None), errors="coerce")
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].replace("", None).astype("string")
    return df


def publicar(ids=None):
    """Vuelca a Parquet las corridas indicadas (por defecto, todas las del CSV). Devuelve filas escritas."""
    import pandas as pd  # solo aquí: el resto del job funciona con Python estándar

    base = os.path.dirname(cfg.CARPETA_AUDITORIA)  # data/audit
    escritas = {}
    for nombre, archivo, tipos in (("ingesta_carga", cfg.ARCHIVO_AUDITORIA_CARGA, TIPOS_CARGA),
                                   ("ingesta_ejecuciones", cfg.ARCHIVO_AUDITORIA_EJECUCIONES, TIPOS_EJECUCIONES)):
        df = _tabla(pd, archivo, tipos)
        if df is None or df.empty:
            continue
        n = 0
        for rid, g in df.groupby("id_ejecucion"):
            if ids and rid not in ids:
                continue
            carpeta = os.path.join(base, nombre, f"run_id={rid}")
            shutil.rmtree(carpeta, ignore_errors=True)
            os.makedirs(carpeta)
            g.drop(columns="id_ejecucion").to_parquet(os.path.join(carpeta, "part-0.parquet"), index=False)
            n += len(g)
        escritas[nombre] = n
    return escritas


if __name__ == "__main__":
    print(publicar())
