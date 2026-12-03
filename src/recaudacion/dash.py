"""Utilidades comunes de los 6 dashboards (leen SOLO la capa Gold y la auditoría)."""
from __future__ import annotations

from functools import lru_cache
from html import escape

import pandas as pd

from . import config

CATS = config.CATEGORIAS
COLOR_CAT = {"A": "#002147", "B": "#1f4e8c", "C": "#2e86c1", "D": "#5dade2", "E": "#f5b041", "F": "#e67e22", "G": "#a04000",
             "SIN": "#9B9B9B", "TOTAL": "#444444"}
COLOR_SEM = {"verde": "#27ae60", "ambar": "#f1c40f", "rojo": "#c0392b"}
PLANTILLA = "plotly_white"


@lru_cache(maxsize=None)
def gold(nombre: str) -> pd.DataFrame:
    """Lee una tabla Gold completa en pandas (son tablas chicas). Cache por sesión."""
    return pd.read_parquet(config.GOLD_DIR / nombre)


def recargar() -> None:
    gold.cache_clear()


def indicadores() -> pd.DataFrame:
    return gold("dim_indicador").set_index("indicador_id")


def anios_disponibles(ind: str | None = None) -> list[int]:
    r = gold("fact_indicador_resumen")
    if ind:
        r = r[r["indicador_id"] == ind]
    return sorted(int(a) for a in r["anio"].dropna().unique())


def etiqueta_anio(a: int) -> str:
    d = gold("dim_anio").set_index("anio")
    if a in d.index and bool(d.loc[a, "es_parcial"]):
        return f"{a} (parcial, hasta mes {int(d.loc[a, 'mes_max_siaf'])})"
    return str(a)


def opciones_anio(ind: str | None = None) -> list[tuple[str, int]]:
    return [(etiqueta_anio(a), a) for a in anios_disponibles(ind)]


def resumen(ind: str, anio: int, tipo: str = "Todos") -> pd.DataFrame:
    r = gold("fact_indicador_resumen")
    r = r[(r["indicador_id"] == ind) & (r["anio"] == anio) & (r["tipo_muni"] == tipo)].copy()
    orden = {c: i for i, c in enumerate(CATS + ["TOTAL"])}
    return r.sort_values("categoria", key=lambda s: s.map(orden))


def fmt(v, formato: str) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    if formato == "pct":
        return f"{v * 100:,.1f}%"
    if formato == "soles":
        return f"S/ {v:,.0f}"
    if formato == "millones":
        return f"S/ {v / 1e6:,.1f} M"
    return f"{v:,.2f}"


def tarjetas(items: list[tuple[str, str, str]]) -> str:
    """items = [(titulo, valor, nota)] -> HTML de tarjetas."""
    cel = "".join(
        f"<div style='flex:1;min-width:150px;background:#f4f6f8;border-left:5px solid #002147;border-radius:6px;padding:10px 14px;margin:4px'>"
        f"<div style='font-size:12px;color:#555'>{escape(t)}</div><div style='font-size:24px;font-weight:600;color:#002147'>{escape(v)}</div>"
        f"<div style='font-size:11px;color:#777'>{escape(n)}</div></div>" for t, v, n in items)
    return f"<div style='display:flex;flex-wrap:wrap'>{cel}</div>"


def banner(texto: str, nivel: int = 1) -> str:
    if nivel == 1:
        return f"<div style=\"background-color:#002147; color:white; padding:10px; border-radius:5px; font-size:18px\">{escape(texto)}</div>"
    return f"<div style=\"background-color:#9B9B9B; color:white; padding:8px; border-radius:5px; font-size:13px\">{escape(texto)}</div>"


def tabla_metas(df: pd.DataFrame, formato: str) -> "pd.io.formats.style.Styler":
    """Tabla A / C / P / latencia / semáforo por categoría, con colores de semáforo."""
    t = df[["categoria", "n", "A", "C", "P", "latencia", "indice_potencialidad", "pct_verde", "pct_ambar", "pct_rojo"]].copy()
    t.columns = ["Categoría", "n", "Actual (A)", "Meta (C)", "Potencial (P)", "Latencia", "Índice potencial.", "% verde", "% ámbar", "% rojo"]
    f = {"Actual (A)": lambda v: fmt(v, formato), "Meta (C)": lambda v: fmt(v, formato), "Potencial (P)": lambda v: fmt(v, formato),
         "Latencia": lambda v: fmt(v, "pct"), "Índice potencial.": lambda v: fmt(v, "pct"),
         "% verde": lambda v: fmt(v, "pct"), "% ámbar": lambda v: fmt(v, "pct"), "% rojo": lambda v: fmt(v, "pct"), "n": "{:,.0f}"}
    sty = t.style.format(f, na_rep="—").hide(axis="index")
    fn_map = getattr(sty, "map", None) or getattr(sty, "applymap")
    sty = fn_map(lambda v: f"color:{COLOR_SEM['verde']}", subset=["% verde"])
    sty = getattr(sty, "map", None) or getattr(sty, "applymap")
    sty = sty(lambda v: "color:#b7950b", subset=["% ámbar"])
    fn_rojo = getattr(sty, "map", None) or getattr(sty, "applymap")
    sty = fn_rojo(lambda v: f"color:{COLOR_SEM['rojo']}", subset=["% rojo"])
    return sty


def aviso_n(df: pd.DataFrame) -> str:
    vacias = df[(df["categoria"].isin(CATS)) & (df["n"] == 0)]["categoria"].tolist()
    chicas = df[(df["categoria"].isin(CATS)) & (df["n"] > 0) & (df["n"] < 50)]["categoria"].tolist()
    msg = []
    if vacias:
        msg.append(f"Sin datos en {', '.join(vacias)} (no es un error: la fuente no los cubre).")
    if chicas:
        msg.append(f"n pequeño (< 50) en {', '.join(chicas)}: leer con cautela.")
    return " ".join(msg)
