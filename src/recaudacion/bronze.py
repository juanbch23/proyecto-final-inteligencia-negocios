"""Capa BRONZE: copia fiel de las fuentes, todo como texto, con columnas de linaje.

- No se interpretan tipos (se conservan ceros iniciales de ubigeo, SEC_EJEC, etc.).
- Se agregan _archivo, _run_id, _ingest_ts. Las filas mal formadas quedan marcadas en _corrupt_record.
- Única transformación: se descartan columnas con datos personales (CORREO, USUARIO_ENVIO_ID) y se
  sanean caracteres que Parquet no admite en nombres de columna. Ambas cosas quedan en auditoría.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from pyspark.sql import functions as F

from . import config, esquemas
from .audit import Auditor
from .io_utils import CORRUPT, contar_lineas, leer_csv_texto, sha256, sniff_csv

PATRON_SIAF = re.compile(r"^(\d{4})-Ingreso(?:-(Diario|Mensual))?\.csv$", re.IGNORECASE)


def _ingerir_archivo(spark, aud: Auditor, fuente: str, path: Path, destino: str, spec: dict | None,
                     multilinea: bool = False, descartar: list[str] | None = None, extra_cols: dict | None = None,
                     verificar_lineas: bool = True) -> int:
    objeto = f"bronze/{Path(destino).relative_to(config.BRONZE_DIR)}"
    with aud.etapa("bronze", objeto, fuente=fuente, archivo=path.name) as e:
        info = sniff_csv(path)
        digest = sha256(path)
        lineas = contar_lineas(path) if (verificar_lineas and not multilinea) else None
        aud.archivo(fuente, path, info, sha256=digest, lineas_datos=lineas)

        df = leer_csv_texto(spark, path, info, multilinea=multilinea)

        # columnas esperadas
        if spec:
            _, f_req, f_opc = esquemas.resolver(info["columnas"], spec)
            aud.check("bronze", objeto, "columnas_requeridas_presentes", observado=len(f_req), esperado=0,
                      severidad="error", detalle=f"faltan: {f_req}" if f_req else None)
            aud.check("bronze", objeto, "columnas_opcionales_ausentes", observado=len(f_opc),
                      detalle=f"ausentes: {f_opc}" if f_opc else None)

        # datos personales
        pii = [c for c in df.columns if c.upper() in {p.upper() for p in (descartar or [])}]
        if pii:
            df = df.drop(*pii)
            aud.check("bronze", objeto, "columnas_pii_descartadas", observado=len(pii), detalle=str(pii))

        df = df.withColumn("_archivo", F.lit(path.name)).withColumn("_run_id", F.lit(aud.run_id)) \
               .withColumn("_ingest_ts", F.current_timestamp())
        for k, v in (extra_cols or {}).items():
            df = df.withColumn(k, F.lit(v))

        df.write.mode("overwrite").parquet(destino)
        leido = spark.read.parquet(destino)
        n = leido.count()
        corruptas = leido.filter(F.col(CORRUPT).isNotNull()).count()

        e["filas_in"] = lineas
        e["filas_out"] = n
        e["filas_rechazadas"] = corruptas
        if lineas is not None:
            aud.check("bronze", objeto, "filas_parquet_vs_lineas_csv", observado=n, esperado=lineas,
                      tolerancia=0, severidad="warn",
                      detalle="Spark vs conteo independiente de saltos de línea (líneas en blanco explican diferencias menores)")
        aud.check("bronze", objeto, "filas_mal_formadas", observado=corruptas, esperado=0, tolerancia=0,
                  severidad="warn", detalle="filas con número de campos distinto al de la cabecera")
        aud.check("bronze", objeto, "archivo_no_vacio", observado=n, ok=n > 0, severidad="error")
    return n


# ----------------------------------------------------------------------------- SIAF
def listar_siaf() -> list[dict]:
    out = []
    if not config.RAW_SIAF.exists():
        return out
    for p in sorted(config.RAW_SIAF.iterdir()):
        m = PATRON_SIAF.match(p.name)
        if m:
            out.append({"path": p, "anio": int(m.group(1)), "granularidad": (m.group(2) or "anual").lower()})
    return out


def bronze_siaf(spark, aud: Auditor, anios: list[int] | None = None) -> None:
    """Ingiere TODOS los archivos de los años pedidos (incluidos Diario y Mensual de 2025/2026).
    Qué archivo se usa en silver lo decide config/reglas.json (siaf.fuente_por_anio)."""
    anios = anios or config.ANIOS
    archivos = [a for a in listar_siaf() if a["anio"] in anios]
    faltan = sorted(set(anios) - {a["anio"] for a in archivos})
    aud.check("bronze", "siaf", "anios_con_archivo", observado=len(set(anios)) - len(faltan),
              esperado=len(set(anios)), severidad="error", detalle=f"sin archivo: {faltan}" if faltan else None)
    for a in archivos:
        destino = config.ruta("bronze", "siaf_ingreso", f"anio={a['anio']}", f"granularidad={a['granularidad']}")
        _ingerir_archivo(spark, aud, "SIAF", a["path"], destino, esquemas.SIAF)


# ----------------------------------------------------------------------------- RENAMU
def _extraer_renamu(aud: Auditor) -> None:
    """El job de ingesta baja el .zip del RENAMU; aquí se extrae la base CSV a renamu/_extraido/."""
    zips = sorted(config.RAW_RENAMU.glob("*.zip")) if config.RAW_RENAMU.exists() else []
    if not zips:
        return
    destino = config.RAW_RENAMU / "_extraido"
    destino.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zips[-1]) as z:
        bases = [n for n in z.namelist() if n.lower().endswith(".csv") and "base" in Path(n).name.lower()]
        for n in bases:
            (destino / Path(n).name).write_bytes(z.read(n))
    aud.check("bronze", "renamu", "csv_extraido_del_zip", observado=len(bases), ok=len(bases) > 0,
              severidad="error", detalle=f"{zips[-1].name} -> {[Path(n).name for n in bases]}")


def bronze_renamu(spark, aud: Auditor) -> None:
    _extraer_renamu(aud)
    carpetas = [config.RAW_RENAMU, config.RAW_RENAMU / "_extraido"]
    candidatos = sorted(p for c in carpetas if c.exists() for p in c.glob("*.csv"))
    base = [p for p in candidatos if "base" in p.name.lower()] or candidatos
    if not base:
        aud.check("bronze", "renamu", "archivo_encontrado", observado=0, ok=False, severidad="error",
                  detalle=f"no hay CSV en {config.RAW_RENAMU}")
        raise FileNotFoundError(f"No hay CSV de RENAMU en {config.RAW_RENAMU}")
    destino = config.ruta("bronze", "renamu", "base")
    _ingerir_archivo(spark, aud, "RENAMU", base[0], destino, esquemas.RENAMU, verificar_lineas=False)


# ----------------------------------------------------------------------------- SISMEPRE
def bronze_sismepre(spark, aud: Auditor) -> None:
    for nombre, opts in esquemas.SISMEPRE_ARCHIVOS.items():
        path = config.RAW_SISMEPRE / f"{nombre}.csv"
        if not path.exists():
            aud.check("bronze", f"sismepre/{nombre}", "archivo_encontrado", observado=0, ok=False,
                      severidad="error", detalle=f"no existe {path}")
            raise FileNotFoundError(path)
        destino = config.ruta("bronze", "sismepre", nombre)
        _ingerir_archivo(spark, aud, "SISMEPRE", path, destino, esquemas.SISMEPRE[nombre],
                         multilinea=opts["multilinea"], descartar=config.SISMEPRE["pii_columnas"])


# ----------------------------------------------------------------------------- Categorías (CSV del profesor)
def bronze_categorias(spark, aud: Auditor) -> None:
    path = config.RAW_CATEGORIAS / config.CATEGORIA_REGLA["archivo_csv"]
    if not path.exists():
        aud.check("bronze", "categorias", "archivo_encontrado", observado=0, ok=False, severidad="warn",
                  detalle=f"no existe {path}: la categoría saldrá solo de SISMEPRE")
        return
    _ingerir_archivo(spark, aud, "CATEGORIAS", path, config.ruta("bronze", "categorias_csv"), None)


def run(spark, aud: Auditor, fuentes: list[str] | None = None, anios: list[int] | None = None) -> None:
    fuentes = fuentes or ["siaf", "renamu", "sismepre"]
    if "siaf" in fuentes:
        bronze_siaf(spark, aud, anios)
    if "renamu" in fuentes:
        bronze_renamu(spark, aud)
    if "sismepre" in fuentes:
        bronze_sismepre(spark, aud)
        bronze_categorias(spark, aud)
