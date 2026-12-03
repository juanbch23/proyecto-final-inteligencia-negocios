"""Datos de los 6 dashboards, leídos SOLO de la capa gold (y de la auditoría para el de calidad).

Regla: aquí no se adivina nada. Cada dashboard usa tablas y columnas fijas de gold; si una tabla
falta, se lanza un error (no hay "datos de respaldo"). Lo que el HTML muestra es exactamente lo
que devuelven estas funciones, y tests/verificar_cifras.py lo compara con un cálculo independiente.
"""
from __future__ import annotations

import csv
import re
import math
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from .audit import leer

CATS = list(config.CATEGORIAS)            # A..G


# ----------------------------------------------------------------------------- utilidades
def gold(tabla: str) -> pd.DataFrame:
    ruta = Path(config.GOLD_DIR) / tabla
    if not ruta.exists():
        raise FileNotFoundError(f"Falta la tabla gold '{tabla}' ({ruta}). Corre primero el pipeline.")
    df = pd.read_parquet(ruta)
    return df.drop(columns=[c for c in ("_run_id", "_proc_ts") if c in df.columns])


def _f(x, nd=6):
    """Número JSON-seguro (NaN/None -> None)."""
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(x) or math.isinf(x)) else round(x, nd)


def _i(x):
    v = _f(x)
    return None if v is None else int(v)


def _anios_info() -> dict:
    a = gold("dim_anio").sort_values("anio")
    return {int(r.anio): {"parcial": bool(r.es_parcial), "mes_max": _i(r.mes_max_siaf), "fuente": r.fuente_siaf}
            for r in a.itertuples()}


def _resumen() -> pd.DataFrame:
    return gold("fact_indicador_resumen")


def _fila_resumen(res, ind, anio, cat, tipo="Todos") -> dict:
    r = res[(res.indicador_id == ind) & (res.anio == anio) & (res.categoria == cat) & (res.tipo_muni == tipo)]
    if r.empty:
        return {"n": 0}
    r = r.iloc[0]
    return {"n": _i(r.n) or 0, "A": _f(r.A), "p10": _f(r.p10), "p25": _f(r.p25), "p75": _f(r.p75),
            "p90": _f(r.p90), "P": _f(r.P), "C": _f(r.C), "agregado": _f(r.agregado),
            "latencia": _f(r.latencia), "pct_verde": _f(r.get("pct_verde")), "pct_ambar": _f(r.get("pct_ambar")),
            "pct_rojo": _f(r.get("pct_rojo"))}


def _municipalidades_por_categoria() -> dict:
    """Municipalidades del universo (SEC_EJEC municipales del SIAF) por categoría."""
    dim = gold("dim_municipalidad")
    d = dim[dim["en_siaf"]]
    out = {k: int((d.categoria == k).sum()) for k in CATS + ["SIN"]}
    out["TOTAL"] = int(len(d))
    return out


# ----------------------------------------------------------------------------- D1 · SIAF (3.1)
def datos_d1() -> dict:
    s = gold("fact_siaf_muni_anio")
    res = _resumen()
    info = _anios_info()

    def agrega(df):
        pim, rec = df.pim.sum(), df.recaudado.sum()
        con_pim = df[df.pim > 0]
        con_pia = df[df.pia > 0]   # razón PIM / PIA solo donde hay PIA (hay rubros con PIM sin PIA)
        return {"pim_pia": _f(con_pia.pim.sum() / con_pia.pia.sum()) if len(con_pia) and con_pia.pia.sum() else None,"n_entidades": int(df.sec_ejec.nunique()), "pia": _f(df.pia.sum(), 0), "pim": _f(pim, 0),
                "recaudado": _f(rec, 0), "ejecucion": _f(rec / pim) if pim else None,
                "pct_alcanzan_pim": _f((con_pim.recaudado >= con_pim.pim).mean()) if len(con_pim) else None,
                "recaudado_sf": _f(df.recaudado_sf.sum(), 0), "pim_sf": _f(df.pim_sf.sum(), 0)}

    serie = {}
    for anio, g in s.groupby("anio"):
        a = int(anio)
        serie[a] = {"TODAS": {**agrega(g), **{"mediana": _fila_resumen(res, "3.1", a, "TOTAL").get("A")}}}
        for cat in CATS + ["SIN"]:
            gc = g[g.categoria == cat]
            if len(gc):
                fila = _fila_resumen(res, "3.1", a, cat) if cat in CATS else {}
                serie[a][cat] = {**agrega(gc), "mediana": fila.get("A"), "p25": fila.get("p25"), "p75": fila.get("p75")}
    return {"anios": sorted(serie), "anios_info": {str(k): v for k, v in info.items()},
            "categorias": ["TODAS"] + CATS + ["SIN"], "serie": {str(k): v for k, v in serie.items()}}


# ----------------------------------------------------------------------------- D2 · RENAMU (3.2-3.4)
IND_D2 = ["3.2", "3.2b", "3.3", "3.3b", "3.3c", "3.3d", "3.4", "3.4b"]


def datos_d2() -> dict:
    res = _resumen()
    ind = gold("dim_indicador").set_index("indicador_id")
    anio = int(config.RENAMU["anio_finanzas"])
    indicadores = {}
    for i in IND_D2:
        indicadores[i] = {"nombre": ind.loc[i, "nombre"], "formula": ind.loc[i, "formula"],
                          "direccion": ind.loc[i, "direccion"],
                          "por_cat": {c: _fila_resumen(res, i, anio, c) for c in CATS + ["TOTAL"]}}
    comp = gold("mart_composicion")
    composicion = {}
    for tipo in ("ingreso", "gasto"):
        t = comp[comp.tipo == tipo]
        composicion[tipo] = {"componentes": list(dict.fromkeys(t.componente)),
                             "por_cat": {c: {r.componente: _f(r.pct_agregado) for r in t[t.categoria == c].itertuples()}
                                         for c in CATS + ["TOTAL"]}}
    return {"anio": anio, "categorias": CATS + ["TOTAL"], "indicadores": indicadores, "composicion": composicion}


# ----------------------------------------------------------------------------- D3 · cobranza predial (3.5)
def datos_d3() -> dict:
    res = _resumen()
    m = gold("fact_indicador_muni")
    m = m[m.indicador_id == "3.5"]
    munis = _municipalidades_por_categoria()
    anios = sorted(int(a) for a in m[m.valido].anio.unique())
    por_anio = {}
    for a in anios:
        ma = m[m.anio == a]
        d = {}
        for c in CATS + ["TOTAL"]:
            sub = ma if c == "TOTAL" else ma[ma.categoria == c]
            if c == "TOTAL":
                sub = sub[sub.categoria.isin(CATS)]
            val = sub[sub.valido]
            d[c] = {**_fila_resumen(res, "3.5", a, c),
                    "municipalidades_categoria": munis.get(c),
                    "reportan": int(len(sub)),
                    "excluidas_mayor_150": int((sub.motivo_exclusion == "cobranza_mayor_150pct").sum()),
                    "sin_emision": int((sub.motivo_exclusion == "sin_emision").sum()),
                    "valores": [round(float(v), 4) for v in sorted(val.valor)]}
        por_anio[str(a)] = d
    info = _anios_info()
    return {"anios": anios, "anios_info": {str(k): v for k, v in info.items()}, "categorias": CATS + ["TOTAL"],
            "por_anio": por_anio}


# ----------------------------------------------------------------------------- D4 · capacidad (3.9)
def datos_d4() -> dict:
    res = _resumen()
    pr = gold("mart_practicas_capacidad")
    pr = pr[pr.tipo_muni == "Todos"]
    practicas = []
    for (fuente, practica), g in pr.groupby(["fuente", "practica"], sort=False):
        practicas.append({"fuente": fuente, "practica": practica, "etiqueta": g.etiqueta.iloc[0],
                          "por_cat": {r.categoria: {"n": int(r.n), "n_si": _i(r.n_si), "pct_si": _f(r.pct_si)}
                                      for r in g.itertuples() if r.categoria in CATS + ["TOTAL"]}})
    practicas.sort(key=lambda p: (p["fuente"] != "RENAMU", p["etiqueta"]))
    anio = int(config.RENAMU["anio_gestion"])
    sub = {i: {c: _fila_resumen(res, i, anio, c) for c in CATS + ["TOTAL"]} for i in ("3.9", "3.9a", "3.9b")}
    return {"anio": anio, "categorias": CATS + ["TOTAL"], "practicas": practicas, "indices": sub}


# ----------------------------------------------------------------------------- D5 · capacidad vs cobranza (3.8, 3.6, 3.7)
def datos_d5() -> dict:
    res = _resumen()
    cc = gold("mart_cobranza_capacidad")
    rho = gold("mart_correlacion_capacidad")
    pts = gold("fact_cobranza_capacidad_muni")
    anios = sorted(int(a) for a in cc.anio.unique())
    grupos = ["A", "B", "C", "D", "E", "A-E"]
    terciles, puntos, otros = {}, {}, {}
    for a in anios:
        terciles[str(a)] = {}
        for g in grupos:
            t = cc[(cc.anio == a) & (cc.categoria == g)]
            terciles[str(a)][g] = {r.nivel: {"n": int(r.n), "mediana": _f(r.mediana_cobranza),
                                             "indice_min": _f(r.indice_min), "indice_max": _f(r.indice_max)}
                                   for r in t.itertuples()}
        p = pts[pts.anio == a]
        puntos[str(a)] = {g: [[round(float(r.indice), 3), round(float(r.cobranza), 4)] for r in
                              (p if g == "A-E" else p[p.categoria == g]).itertuples()] for g in grupos}
        otros[str(a)] = {i: {c: _fila_resumen(res, i, a, c) for c in CATS + ["TOTAL"]} for i in ("3.6", "3.7")}
    rhos = {f"{int(r.anio)}|{r.ambito}": {"n": int(r.n), "rho": _f(r.rho)} for r in rho.itertuples()}
    return {"anios": anios, "grupos": grupos, "terciles": terciles, "puntos": puntos, "otros": otros, "rho": rhos,
            "categorias": CATS + ["TOTAL"]}


# ----------------------------------------------------------------------------- D6 · calidad
def _ultimo_por_control(dq: pd.DataFrame) -> pd.DataFrame:
    dq = dq.sort_values("ts")
    return dq.drop_duplicates(["capa", "objeto", "control"], keep="last")


ANIO_CRUCE = 2021   # año del cruce SIAF–SISMEPRE en la tarjeta (mismo corte que RENAMU finanzas y D5)


def fuente_control(capa: str, objeto: str, control: str = "") -> str:
    """Fuente de datos a la que pertenece un control de calidad (misma regla que la columna dq_checks[fuente] de Power BI)."""
    o = objeto.lower()
    if "dim_municipalidad" in o:   # el cruce de fuentes también asigna la categoría: esos controles van a "Categorías"
        return "Categorías" if "categoria" in control.lower() else "Cruce entre fuentes"
    if capa == "gold":
        return "Indicadores (gold)"
    if "categorias" in o or "sismepre_categoria" in o:
        return "Categorías"
    for clave, nombre in (("siaf", "SIAF"), ("sismepre", "SISMEPRE"), ("renamu", "RENAMU")):
        if clave in o:
            return nombre
    return "Otros"


def _resumen_cruce(g: pd.DataFrame) -> dict:
    return {"n": int(len(g)), "mediana": _f(g.ratio.median()) if len(g) else None,
            "pct_dentro_5": _f(((g.ratio - 1).abs() <= 0.05).mean()) if len(g) else None}


def datos_d6() -> dict:
    dim = gold("dim_municipalidad")
    ren = dim[dim.en_renamu]
    cobertura = {
        "renamu_total": int(len(ren)),
        "renamu_con_categoria": int((ren.categoria != "SIN").sum()),
        "por_categoria": {c: int((ren.categoria == c).sum()) for c in CATS + ["SIN"]},
        "por_fuente": {k: int(v) for k, v in ren.fuente_categoria.value_counts().items()},
        "por_fuente_categoria": {c: {k: int(v) for k, v in ren[ren.categoria == c].fuente_categoria.value_counts().items()}
                                 for c in CATS},
        "renamu_en_siaf": int(ren.en_siaf.sum()),
        "siaf_sin_renamu": int((dim.en_siaf & ~dim.en_renamu).sum()),
    }
    # Consistencia del predial SIAF vs SISMEPRE (por entidad y año)
    s = gold("fact_siaf_muni_anio")[["sec_ejec", "anio", "recaudado_predial_siaf", "categoria"]]
    p = gold("fact_indicador_muni")
    p = p[p.indicador_id == "3.6"][["sec_ejec", "anio", "numerador"]].rename(columns={"numerador": "predial_sismepre"})
    j = s.merge(p, on=["sec_ejec", "anio"])
    j = j[(j.predial_sismepre > 0) & (j.recaudado_predial_siaf > 0)]
    j["ratio"] = j.recaudado_predial_siaf / j.predial_sismepre
    consistencia = {str(int(a)): {"n": int(len(g)), "mediana": _f(g.ratio.median()),
                                  "pct_dentro_10": _f(((g.ratio - 1).abs() <= 0.10).mean()),
                                  "pct_dentro_5": _f(((g.ratio - 1).abs() <= 0.05).mean()),
                                  "parcial": int(a) in config.ANIOS_PARCIALES}
                    for a, g in j.groupby("anio")}
    jc = j[j.anio == ANIO_CRUCE]
    cruce = {"anio": ANIO_CRUCE, "TOTAL": _resumen_cruce(jc), **{c: _resumen_cruce(jc[jc.categoria == c]) for c in CATS}}
    # Hallazgos: último estado de cada control
    dq = leer("dq_checks")
    hallazgos, resumen_dq, por_fuente_dq, calidad = [], {}, {}, {}
    if not dq.empty:
        u = _ultimo_por_control(dq)
        u = u.assign(fuente=[fuente_control(c, o, k) for c, o, k in zip(u.capa, u.objeto, u.control)])
        por_fuente_dq = {f: {k: int(v) for k, v in g.estado.value_counts().items()} for f, g in u.groupby("fuente")}

        def _ctrl(nombre):
            r = u[u.control == nombre]
            return (None, None) if r.empty else (_f(r.iloc[-1].observado, 4), None if pd.isna(r.iloc[-1].detalle) else str(r.iloc[-1].detalle))
        calidad["rutas_coinciden"], det = _ctrl("csv_vs_sismepre_misma_categoria")
        m = re.match(r"\s*(\d+) de (\d+)", det or "")
        calidad["rutas_iguales"], calidad["rutas_comparadas"] = (int(m.group(1)), int(m.group(2))) if m else (None, None)
        calidad["sismepre_filas_cero"], _ = _ctrl("pct_filas_todo_cero")
        calidad["renamu_celdas_blanco"], _ = _ctrl("pct_celdas_en_blanco")
        resumen_dq = {capa: {k: int(v) for k, v in g.estado.value_counts().items()} for capa, g in u.groupby("capa")}
        h = u[u.estado.isin(["ALERTA", "ERROR"])].sort_values(["estado", "capa", "objeto"])
        hallazgos = [{"capa": r.capa, "objeto": r.objeto, "control": r.control, "estado": r.estado,
                      "observado": _f(r.observado, 4), "esperado": _f(r.esperado, 4),
                      "detalle": None if pd.isna(r.detalle) else str(r.detalle)[:220]} for r in h.itertuples()]
    controles = [{"clave": r.clave, "descripcion": r.descripcion, "observado": _f(r.observado, 4),
                  "referencia_documento": _f(r.referencia_documento, 4), "estado": r.estado}
                 for r in gold("controles_documento").itertuples()]
    # Auditoría del job de ingesta (Parquet: data/audit/ingesta_ejecuciones e ingesta_carga)
    ingesta = {"ejecucion": None, "archivos": []}
    ej = leer("ingesta_ejecuciones")
    if not ej.empty:
        ej = ej[ej.resultado != "SOLO_DESCUBRIMIENTO"].sort_values("inicio")
    if not ej.empty:
        u = ej.iloc[-1]
        ingesta["ejecucion"] = {"id_ejecucion": u.run_id, "inicio": str(u.inicio), "fin": str(u.fin).replace(" ", "T"),
                                "segundos": _f(u.segundos), "archivos_descubiertos": int(u.archivos_descubiertos),
                                "gb_descargados": _f(u.gb_descargados), "resultado": u.resultado}
        ca = leer("ingesta_carga", u.run_id)
        ingesta["archivos"] = [{"fuente": r.fuente, "archivo": r.archivo, "metodo_obtencion": r.metodo_obtencion,
                                "estado": r.estado, "bytes": None if pd.isna(r.bytes) else int(r.bytes),
                                "filas": None if pd.isna(r.filas) else int(r.filas),
                                "segundos": None if pd.isna(r.segundos) else float(r.segundos),
                                "sha256": None if pd.isna(r.sha256) else r.sha256}
                               for r in ca.itertuples()]
    return {"cobertura": cobertura, "consistencia_predial": consistencia, "cruce_sismepre_siaf": cruce,
            "calidad": calidad, "controles_por_fuente": por_fuente_dq, "resumen_dq": resumen_dq,
            "hallazgos": hallazgos, "controles": controles, "ingesta": ingesta}


TODOS = {"d1": datos_d1, "d2": datos_d2, "d3": datos_d3, "d4": datos_d4, "d5": datos_d5, "d6": datos_d6}
