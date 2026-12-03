"""SparkSession y helpers comunes."""
from __future__ import annotations

import os
import tempfile

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F


def get_spark(app_name: str = "RecaudacionMunicipal") -> SparkSession:
    """Sesión local. Ajusta con RM_SPARK_MEM (ej. 6g), RM_SHUFFLE y RM_CORES si hace falta."""
    mem = os.environ.get("RM_SPARK_MEM", "4g")
    shuffle = os.environ.get("RM_SHUFFLE", "64")
    cores = os.environ.get("RM_CORES", "*")
    tmp = os.environ.get("RM_SPARK_TMP", os.path.join(tempfile.gettempdir(), "spark_tmp"))
    os.makedirs(tmp, exist_ok=True)
    spark = (
        SparkSession.builder.master(f"local[{cores}]").appName(app_name)
        .config("spark.driver.memory", mem)
        .config("spark.sql.shuffle.partitions", shuffle)
        .config("spark.sql.adaptive.enabled", "true")
        .config("spark.sql.adaptive.coalescePartitions.enabled", "true")
        .config("spark.sql.session.timeZone", "America/Lima")
        .config("spark.sql.parquet.compression.codec", "snappy")
        .config("spark.sql.sources.partitionOverwriteMode", "dynamic")
        .config("spark.local.dir", tmp)
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.sql.legacy.timeParserPolicy", "LEGACY")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


# ---------- limpieza de texto / números -------------------------------------------------
def txt(c) -> "F.Column":
    """Trim; cadena vacía -> NULL."""
    x = F.trim(F.col(c) if isinstance(c, str) else c)
    return F.when(x == "", F.lit(None)).otherwise(x)


def num(c) -> "F.Column":
    """Texto -> double. Coma decimal -> punto. Lo no convertible queda NULL."""
    x = txt(c)
    return F.regexp_replace(x, ",", ".").cast("double")


def entero(c) -> "F.Column":
    return num(c).cast("int")


def es_vacio(c) -> "F.Column":
    return txt(c).isNull()


def codigo(c, ancho: int) -> "F.Column":
    """Código geográfico como texto con ceros a la izquierda (acepta '7', '07', '7.0')."""
    x = F.regexp_replace(txt(c), r"\.0+$", "")
    return F.when(x.isNull(), F.lit(None)).otherwise(F.lpad(x, ancho, "0"))


def guardar(df: DataFrame, ruta: str, run_id: str, particion: str | None = None, coalesce: int | None = None) -> int:
    """Escribe parquet (overwrite) agregando columnas de linaje. Devuelve filas escritas."""
    out = df.withColumn("_run_id", F.lit(run_id)).withColumn("_proc_ts", F.current_timestamp())
    if coalesce:
        out = out.coalesce(coalesce)
    w = out.write.mode("overwrite")
    if particion:
        w = w.partitionBy(particion)
    w.parquet(ruta)
    return out.sparkSession.read.parquet(ruta).count()
