#!/usr/bin/env python
"""Ejecuta el pipeline medallón. Ejemplos:
    python scripts/run_pipeline.py                       # bronze + silver + gold, años de reglas.json
    python scripts/run_pipeline.py --capas silver gold   # solo recalcular silver y gold
    python scripts/run_pipeline.py --capas bronze --fuentes siaf --anios 2024 2025
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from recaudacion import bronze, config, gold, silver  # noqa: E402
from recaudacion.audit import Auditor  # noqa: E402
from recaudacion.spark_utils import get_spark  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--capas", nargs="+", default=["bronze", "silver", "gold"], choices=["bronze", "silver", "gold"])
    ap.add_argument("--fuentes", nargs="+", default=["siaf", "renamu", "sismepre"], choices=["siaf", "renamu", "sismepre"])
    ap.add_argument("--anios", nargs="+", type=int, default=None)
    a = ap.parse_args()
    config.asegurar_directorios()
    spark = get_spark("RecaudacionMunicipal")
    aud = Auditor(spark=spark, descripcion=f"capas={a.capas} fuentes={a.fuentes} anios={a.anios or config.ANIOS}")
    print("run_id:", aud.run_id, "|", config.resumen())
    try:
        if "bronze" in a.capas:
            bronze.run(spark, aud, a.fuentes, a.anios)
        if "silver" in a.capas:
            silver.run(spark, aud, a.anios, a.fuentes)
        if "gold" in a.capas:
            gold.run(spark, aud, a.anios)
    finally:
        aud.guardar()
        df = aud.resumen_checks()
        if not df.empty:
            print(df.groupby("estado").size().to_string())
        spark.stop()


if __name__ == "__main__":
    main()
