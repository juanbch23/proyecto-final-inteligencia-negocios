"""Registro de auditoría del pipeline.

Cuatro tablas Parquet en data/audit/ (se agregan, nunca se sobrescriben):

  pipeline_runs   una fila por etapa ejecutada: capa, objeto, filas in/out/rechazadas, duración, estado, error.
  dq_checks       una fila por control de calidad: observado vs esperado, severidad y estado.
  file_manifest   una fila por archivo fuente: tamaño, SHA-256, separador, codificación, columnas, líneas.
  ejecuciones     una fila por corrida (run_id): usuario, host, versiones, hash de reglas.json, commit git.

Cada tabla de bronze/silver/gold lleva además _run_id y _proc_ts para trazar de qué corrida viene cada fila.
"""
from __future__ import annotations

import getpass
import hashlib
import json
import platform
import socket
import subprocess
import time
import traceback
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import __version__, config

ESTADOS_OK = {"OK", "INFO"}


def nuevo_run_id() -> str:
    return datetime.now().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]


def _git_commit() -> str | None:
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=config.BASE_DIR,
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or None
    except Exception:
        return None


class Auditor:
    def __init__(self, run_id: str | None = None, spark=None, descripcion: str = ""):
        self.run_id = run_id or nuevo_run_id()
        self._etapas: list[dict] = []
        self._checks: list[dict] = []
        self._archivos: list[dict] = []
        config.asegurar_directorios()
        self._registrar_ejecucion(spark, descripcion)

    # ------------------------------------------------------------------ ejecución
    def _registrar_ejecucion(self, spark, descripcion):
        reglas_hash = hashlib.sha256(config.REGLAS_PATH.read_bytes()).hexdigest()[:16]
        fila = {
            "run_id": self.run_id, "inicio_ts": pd.Timestamp.now(), "usuario": getpass.getuser(),
            "host": socket.gethostname(), "so": platform.platform(), "python": platform.python_version(),
            "spark": getattr(spark, "version", None), "version_pipeline": __version__,
            "reglas_sha256": reglas_hash, "git_commit": _git_commit(), "descripcion": descripcion,
            "anios": f"{config.ANIO_INI}-{config.ANIO_FIN}",
        }
        self._volcar("ejecuciones", [fila], "inicio")

    # ------------------------------------------------------------------ etapas
    @contextmanager
    def etapa(self, capa: str, objeto: str, fuente: str | None = None, **meta):
        """Mide una etapa. Dentro del bloque se completan e['filas_in'], e['filas_out'], etc."""
        e = {"run_id": self.run_id, "capa": capa, "objeto": objeto, "fuente": fuente,
             "inicio_ts": pd.Timestamp.now(), "filas_in": None, "filas_out": None,
             "filas_excluidas": None, "filas_rechazadas": None, "estado": "OK", "error": None,
             "detalle": None, **meta}
        t0 = time.time()
        print(f"[{capa}] {objeto} ...", flush=True)
        try:
            yield e
        except Exception as ex:  # se registra y se vuelve a lanzar: nunca se oculta un fallo
            e["estado"] = "ERROR"
            e["error"] = f"{type(ex).__name__}: {ex}"[:2000]
            e["detalle"] = traceback.format_exc()[-3000:]
            raise
        finally:
            e["fin_ts"] = pd.Timestamp.now()
            e["duracion_s"] = round(time.time() - t0, 2)
            if isinstance(e.get("detalle"), (dict, list)):
                e["detalle"] = json.dumps(e["detalle"], ensure_ascii=False, default=str)
            self._etapas.append(e)
            self.guardar()
            print(f"[{capa}] {objeto} -> {e['estado']} en {e['duracion_s']} s "
                  f"(in={e['filas_in']}, out={e['filas_out']}, rech={e['filas_rechazadas']})", flush=True)

    # ------------------------------------------------------------------ controles
    def check(self, capa: str, objeto: str, nombre: str, observado=None, esperado=None, tolerancia=0.0,
              severidad: str = "warn", ok: bool | None = None, detalle: str | None = None) -> str:
        """Registra un control. severidad: 'info' | 'warn' | 'error'.

        - Con `ok` explícito, ese booleano decide.
        - Con `esperado`, pasa si |observado-esperado| <= tolerancia.
        - Sin ninguno de los dos queda como INFO (solo deja la cifra registrada).
        """
        if ok is None and esperado is not None and observado is not None:
            ok = abs(float(observado) - float(esperado)) <= float(tolerancia or 0)
        elif ok is None and esperado is not None and observado is None:
            ok = False
        if ok is None:
            estado = "INFO"
        elif ok:
            estado = "OK"
        else:
            estado = "ERROR" if severidad == "error" else "ALERTA"
        self._checks.append({
            "run_id": self.run_id, "ts": pd.Timestamp.now(), "capa": capa, "objeto": objeto, "control": nombre,
            "estado": estado, "severidad": severidad,
            "observado": _num(observado), "esperado": _num(esperado), "tolerancia": _num(tolerancia),
            "observado_txt": None if observado is None else str(observado), "detalle": detalle,
        })
        return estado

    def archivo(self, fuente: str, path: Path, info: dict, **extra):
        self._archivos.append({
            "run_id": self.run_id, "ts": pd.Timestamp.now(), "fuente": fuente, "archivo": Path(path).name,
            "ruta": str(path), "bytes": Path(path).stat().st_size,
            "modificado": pd.Timestamp(Path(path).stat().st_mtime, unit="s"),
            "separador": info.get("sep"), "codificacion": info.get("encoding"), "bom": info.get("bom"),
            "n_columnas": info.get("n_columnas"), **extra,
        })

    # ------------------------------------------------------------------ persistencia
    def guardar(self):
        self._volcar("pipeline_runs", self._etapas, "etapas")
        self._volcar("dq_checks", self._checks, "checks")
        self._volcar("file_manifest", self._archivos, "archivos")
        self._etapas, self._checks, self._archivos = [], [], []

    def _volcar(self, tabla: str, filas: list[dict], sufijo: str):
        if not filas:
            return
        df = pd.DataFrame(filas)
        for c in df.columns:
            if df[c].dtype == object:
                df[c] = df[c].astype("string")

        out_df = df.drop(columns=[c for c in ("run_id",) if c in df.columns]).copy()
        for col in out_df.columns:
            if pd.api.types.is_datetime64_any_dtype(out_df[col]):
                out_df[col] = out_df[col].dt.floor("us")

        d = Path(config.AUDIT_DIR) / tabla / f"run_id={self.run_id}"
        d.mkdir(parents=True, exist_ok=True)
        out_df.to_parquet(
            d / f"part-{sufijo}-{int(time.time() * 1000)}.parquet",
            index=False,
        )

    # ------------------------------------------------------------------ resumen
    def resumen_checks(self) -> pd.DataFrame:
        return leer("dq_checks", self.run_id)


def _num(x):
    try:
        return None if x is None else float(x)
    except (TypeError, ValueError):
        return None


def leer(tabla: str, run_id: str | None = None) -> pd.DataFrame:
    """Lee una tabla de auditoría (todas las corridas, o una). Devuelve DataFrame vacío si no existe."""
    base = Path(config.AUDIT_DIR) / tabla
    if not base.exists():
        return pd.DataFrame()
    partes = []
    for d in sorted(base.glob("run_id=*")):
        rid = d.name.split("=", 1)[1]
        if run_id and rid != run_id:
            continue
        for f in d.glob("*.parquet"):
            df = pd.read_parquet(f)
            df.insert(0, "run_id", rid)
            partes.append(df)
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def ultimo_run(tabla: str = "ejecuciones") -> str | None:
    df = leer(tabla)
    if df.empty:
        return None
    col = "inicio_ts" if "inicio_ts" in df.columns else "ts"
    return df.sort_values(col).iloc[-1]["run_id"]
