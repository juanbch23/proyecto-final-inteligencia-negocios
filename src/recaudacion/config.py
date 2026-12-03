"""Rutas, años y reglas del proyecto. Todo lo editable vive en config/reglas.json y en variables RM_*."""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path


def _buscar_base() -> Path:
    env = os.environ.get("RM_BASE_DIR")
    if env:
        return Path(env).resolve()
    aqui = Path(__file__).resolve()
    for p in [aqui, *aqui.parents]:
        if (p / "config" / "reglas.json").exists():
            return p
    return Path.cwd()


BASE_DIR = _buscar_base()
DATA_DIR = Path(os.environ.get("RM_DATA_DIR", BASE_DIR / "data")).resolve()
RAW_DIR = Path(os.environ.get("RM_RAW_DIR", DATA_DIR / "raw")).resolve()

BRONZE_DIR = DATA_DIR / "bronze"
SILVER_DIR = DATA_DIR / "silver"
GOLD_DIR = DATA_DIR / "gold"
AUDIT_DIR = DATA_DIR / "audit"
QUARANTINE_DIR = DATA_DIR / "quarantine"

REGLAS_PATH = BASE_DIR / "config" / "reglas.json"
REGLAS: dict = json.loads(REGLAS_PATH.read_text(encoding="utf-8"))


def _buscar_dir(base: Path, candidatos: list[str]) -> Path:
    """Devuelve la primera carpeta existente (sin distinguir mayúsculas); si no hay, la primera."""
    if base.exists():
        existentes = {p.name.lower(): p for p in base.iterdir() if p.is_dir()}
        for c in candidatos:
            if c.lower() in existentes:
                return existentes[c.lower()]
    return base / candidatos[0]


# Carpetas que llena el job de ingesta (ingesta/job_ingesta_bronce.py): data/raw/<fuente>/.
# Se aceptan también los nombres antiguos de carga manual (dataSIAF, dataREANMU, dataSISMEPRE).
RAW_SIAF = Path(os.environ.get("RM_RAW_SIAF", _buscar_dir(RAW_DIR, ["siaf", "dataSIAF"])))
RAW_RENAMU = Path(os.environ.get("RM_RAW_RENAMU", _buscar_dir(RAW_DIR, ["renamu", "dataREANMU", "dataRENAMU"])))
RAW_SISMEPRE = Path(os.environ.get("RM_RAW_SISMEPRE", _buscar_dir(RAW_DIR, ["sismepre", "dataSISMEPRE"])))
RAW_CATEGORIAS = Path(os.environ.get("RM_RAW_CATEGORIAS", _buscar_dir(RAW_DIR, ["categorias"])))

# Año en curso automático: el pipeline no se edita cuando cambia el año; cada mes el job baja el
# Diario nuevo y el año actual queda marcado como parcial hasta que termine.
_HOY = date.today()
ANIO_INI = int(os.environ.get("RM_ANIO_INICIO", REGLAS["anios"]["inicio"]))  # RM_ANIO_INICIO: solo para pruebas
_fin = REGLAS["anios"]["fin"]
ANIO_FIN = _HOY.year if _fin == "auto" else int(_fin)
ANIOS = list(range(ANIO_INI, ANIO_FIN + 1))
_par = REGLAS["anios"]["parciales"]
ANIOS_PARCIALES = {a for a in ANIOS if a >= _HOY.year} if _par == "auto" else set(_par)

SIAF = REGLAS["siaf"]
SISMEPRE = REGLAS["sismepre"]
RENAMU = REGLAS["renamu"]
UMBRALES = REGLAS["umbrales"]
CUESTIONARIO = REGLAS["cuestionario"]
INDICADORES = {i["id"]: i for i in REGLAS["indicadores"]}
CONTROLES = REGLAS["controles"]
CATEGORIAS = SISMEPRE["categorias_validas"]
CATEGORIA_REGLA = REGLAS["categoria"]


def ruta(capa: str, *partes: str) -> str:
    base = {"bronze": BRONZE_DIR, "silver": SILVER_DIR, "gold": GOLD_DIR,
            "audit": AUDIT_DIR, "quarantine": QUARANTINE_DIR}[capa]
    return str(base.joinpath(*partes))


def asegurar_directorios() -> None:
    for d in (BRONZE_DIR, SILVER_DIR, GOLD_DIR, AUDIT_DIR, QUARANTINE_DIR):
        d.mkdir(parents=True, exist_ok=True)


def resumen() -> dict:
    return {
        "BASE_DIR": str(BASE_DIR), "DATA_DIR": str(DATA_DIR), "RAW_DIR": str(RAW_DIR),
        "RAW_SIAF": str(RAW_SIAF), "RAW_RENAMU": str(RAW_RENAMU), "RAW_SISMEPRE": str(RAW_SISMEPRE), "RAW_CATEGORIAS": str(RAW_CATEGORIAS),
        "anios": f"{ANIO_INI}-{ANIO_FIN}", "anios_parciales": sorted(ANIOS_PARCIALES),
    }
