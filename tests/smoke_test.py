#!/usr/bin/env python
"""Prueba de humo con datos SINTÉTICOS: genera datos, corre bronze->silver->gold y verifica invariantes.
    python tests/smoke_test.py            (tarda ~3-4 min; usa una carpeta temporal, no toca tus datos)
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def main():
    tmp = Path(tempfile.mkdtemp(prefix="rm_smoke_"))
    raw, data = tmp / "raw", tmp / "data"
    subprocess.run([sys.executable, str(BASE / "tools" / "generar_datos_sinteticos.py"), "--out", str(raw)], check=True)
    env = {**os.environ, "RM_RAW_DIR": str(raw), "RM_DATA_DIR": str(data), "RM_SPARK_MEM": "2200m", "RM_SHUFFLE": "4", "RM_CORES": "1",
           "RM_ANIO_INICIO": "2020"}  # los datos sintéticos traen 2020 en adelante
    subprocess.run([sys.executable, str(BASE / "scripts" / "run_pipeline.py")], check=True, env=env)

    os.environ.update(env)
    sys.path.insert(0, str(BASE / "src"))
    import pandas as pd
    from recaudacion import audit

    runs = audit.leer("pipeline_runs")
    assert (runs.estado == "OK").all(), runs[runs.estado != "OK"]
    chk = audit.leer("dq_checks")
    assert not (chk.estado == "ERROR").any(), chk[chk.estado == "ERROR"][["objeto", "control", "detalle"]]

    # total SIAF 2022 recalculado de forma independiente
    d = pd.read_csv(raw / "dataSIAF" / "2022-Ingreso.csv", dtype=str)
    d = d[(d.NIVEL_GOBIERNO == "M") & ~d.EJECUTORA_NOMBRE.str.contains("MANCOMUNIDAD")]
    esperado = d.MONTO_RECAUDADO.str.replace(",", ".").astype(float).sum()
    obtenido = pd.read_parquet(data / "silver" / "siaf_ingreso_anual" / "anio=2022").recaudado.sum()
    assert abs(esperado - obtenido) < 1, (esperado, obtenido)
    for t in ("fact_indicador_muni", "fact_indicador_resumen", "mart_siaf_serie", "mart_composicion", "mart_cobranza_capacidad"):
        assert (data / "gold" / t).exists(), t
    print("\nSMOKE TEST OK  | etapas:", len(runs), "| controles:", chk.estado.value_counts().to_dict())


if __name__ == "__main__":
    main()
