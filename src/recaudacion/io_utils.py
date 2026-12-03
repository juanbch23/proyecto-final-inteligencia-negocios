"""Lectura robusta de CSV (detección de separador/codificación) y utilidades de archivo."""
from __future__ import annotations

import codecs
import hashlib
import re
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.types import StringType, StructField, StructType

CORRUPT = "_corrupt_record"


def sniff_csv(path: str | Path, muestra: int = 262144) -> dict:
    """Detecta BOM, codificación, separador y nombres de columnas leyendo solo el inicio."""
    path = Path(path)
    with open(path, "rb") as f:
        raw = f.read(muestra)
    bom = raw.startswith(codecs.BOM_UTF8)
    try:
        dec = codecs.getincrementaldecoder("utf-8")()
        texto = dec.decode(raw[3:] if bom else raw, final=False)
        enc_py, enc_spark = "utf-8", "UTF-8"
    except UnicodeDecodeError:
        texto = raw.decode("cp1252", errors="replace")
        enc_py, enc_spark = "cp1252", "windows-1252"
    primera = texto.splitlines()[0] if texto else ""
    sep = max([",", ";", "|", "\t"], key=lambda s: primera.count(s))
    cols = [c.strip().strip('"').strip() for c in primera.split(sep)]
    return {"encoding": enc_spark, "encoding_py": enc_py, "bom": bom, "sep": sep, "columnas": cols,
            "n_columnas": len(cols)}


def sanitizar(nombre: str) -> str:
    """Parquet/Spark no admiten ' ,;{}()\\n\\t=' en nombres de columna."""
    n = re.sub(r"[ ,;{}()\n\t=]+", "_", nombre.strip().lstrip("\ufeff"))
    return n.strip("_") or "col"


def nombres_unicos(cols: list[str]) -> list[str]:
    vistos, out = {}, []
    for c in cols:
        base = sanitizar(c)
        k = base.upper()
        if k in vistos:
            vistos[k] += 1
            base = f"{base}_{vistos[k]}"
        else:
            vistos[k] = 0
        out.append(base)
    return out


def leer_csv_texto(spark: SparkSession, path: str | Path, info: dict, multilinea: bool = False) -> DataFrame:
    """Lee el CSV con TODO como texto (no se pierden ceros iniciales) y marca filas mal formadas."""
    nombres = nombres_unicos(info["columnas"])
    schema = StructType([StructField(n, StringType(), True) for n in nombres] + [StructField(CORRUPT, StringType(), True)])
    return (
        spark.read.schema(schema)
        .option("header", "true").option("sep", info["sep"]).option("encoding", info["encoding"])
        .option("mode", "PERMISSIVE").option("columnNameOfCorruptRecord", CORRUPT)
        .option("multiLine", str(multilinea).lower()).option("quote", '"').option("escape", '"')
        .option("ignoreLeadingWhiteSpace", "false").option("ignoreTrailingWhiteSpace", "false")
        .csv(str(path))
    )


def sha256(path: str | Path, bloque: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(bloque):
            h.update(chunk)
    return h.hexdigest()


def contar_lineas(path: str | Path, bloque: int = 8 * 1024 * 1024) -> int:
    """Líneas de datos (sin la cabecera) contando saltos de línea; control independiente de Spark."""
    n, ultimo = 0, b""
    with open(path, "rb") as f:
        while chunk := f.read(bloque):
            n += chunk.count(b"\n")
            ultimo = chunk[-1:]
    if ultimo and ultimo != b"\n":
        n += 1
    return max(n - 1, 0)
