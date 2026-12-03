#!/usr/bin/env python
"""VERIFICACIÓN INDEPENDIENTE: ¿las cifras de los dashboards cuadran con los archivos originales?

No usa Spark ni el código del pipeline: vuelve a calcular las cifras clave con pandas, directamente
desde los CSV de data/raw, y las compara con lo que muestran los dashboards (dashboard_X.json, que es
exactamente lo que va dentro de cada HTML). La única entrada que toma de gold es la CATEGORÍA de cada
municipalidad (es una decisión de negocio, y se verifica aparte: suma de categorías y fuente SISMEPRE).

    python tests/verificar_cifras.py              # todos los años del SIAF (tarda unos minutos)
    python tests/verificar_cifras.py --rapido     # SIAF solo 2009, 2021, 2025 y el año en curso

Deja el resultado en data/audit/verificacion_cifras.csv. Código de salida 1 si algo no cuadra.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
RAW = RAIZ / "data" / "raw"
GOLD = RAIZ / "data" / "gold"
SILVER = RAIZ / "data" / "silver"
DASH = RAIZ / "notebooks" / "dashboards"
REGLAS = json.loads((RAIZ / "config" / "reglas.json").read_text(encoding="utf-8"))
CATS = list("ABCDEFG")
ANIO_ACTUAL = date.today().year

resultados = []


def control(grupo, nombre, independiente, dashboard, tol=1e-6, relativa=False):
    if independiente is None and dashboard is None:
        ok = True
    elif independiente is None or dashboard is None:
        ok = False
    else:
        dif = abs(float(independiente) - float(dashboard))
        lim = tol * max(abs(float(independiente)), 1.0) if relativa else tol
        ok = dif <= lim
    resultados.append({"grupo": grupo, "control": nombre, "independiente": independiente,
                       "dashboard": dashboard, "estado": "OK" if ok else "NO_CUADRA"})


def dash(nombre):
    return json.loads((DASH / f"{nombre}.json").read_text(encoding="utf-8"))


def num(s):
    return pd.to_numeric(s.astype(str).str.strip().str.replace(",", ".", regex=False).replace({"": None, "nan": None}),
                         errors="coerce")


# ----------------------------------------------------------------------------- categoría (de gold)
puente = pd.read_parquet(SILVER / "puente_entidad")[["sec_ejec", "ubigeo", "categoria"]]
dim = pd.read_parquet(GOLD / "dim_municipalidad")
cat_sec = dict(zip(puente.sec_ejec, puente.categoria))
cat_ubi = dict(zip(dim.ubigeo, dim.categoria))
ubi_sec = dict(zip(puente.sec_ejec, puente.ubigeo))


def categoria(sec):
    c = cat_sec.get(sec)
    if c is None or (isinstance(c, float) and np.isnan(c)):
        c = cat_ubi.get(ubi_sec.get(sec), "SIN")
    return c or "SIN"


# ============================================================================= 1. SIAF -> Dashboard 1
def verificar_siaf(anios):
    d1 = dash("dashboard_1_estrategico_siaf")
    fpa = REGLAS["siaf"]["fuente_por_anio"]
    for a in anios:
        gran = fpa.get(str(a), "anual")
        nombre = f"{a}-Ingreso.csv" if gran == "anual" else f"{a}-Ingreso-{gran.capitalize()}.csv"
        ruta = RAW / "siaf" / nombre
        if not ruta.exists():
            continue
        tot = {"pia": 0.0, "pim": 0.0, "rec": 0.0}
        ent = []
        for ch in pd.read_csv(ruta, usecols=["NIVEL_GOBIERNO", "SEC_EJEC", "EJECUTORA_NOMBRE", "MONTO_PIA", "MONTO_PIM",
                                             "MONTO_RECAUDADO"], dtype=str, chunksize=1_000_000, encoding="latin-1"):
            ch = ch[(ch.NIVEL_GOBIERNO.str.strip() == "M") & ~ch.EJECUTORA_NOMBRE.fillna("").str.upper().str.contains("MANCOMUNIDAD")]
            pia, pim, rec = num(ch.MONTO_PIA).fillna(0), num(ch.MONTO_PIM).fillna(0), num(ch.MONTO_RECAUDADO).fillna(0)
            tot["pia"] += pia.sum(); tot["pim"] += pim.sum(); tot["rec"] += rec.sum()
            ent.append(pd.DataFrame({"sec": ch.SEC_EJEC.str.strip(), "pim": pim, "rec": rec}).groupby("sec").sum())
        e = pd.concat(ent).groupby(level=0).sum().round(2)
        con_pim = e[e.pim > 0]
        r = d1["serie"].get(str(a), {}).get("TODAS", {})
        control("D1 SIAF", f"{a} PIA (S/)", round(tot["pia"], 2), r.get("pia"), tol=1e-6, relativa=True)
        control("D1 SIAF", f"{a} PIM (S/)", round(tot["pim"], 2), r.get("pim"), tol=1e-6, relativa=True)
        control("D1 SIAF", f"{a} recaudado (S/)", round(tot["rec"], 2), r.get("recaudado"), tol=1e-6, relativa=True)
        control("D1 SIAF", f"{a} ejecución", round(tot["rec"] / tot["pim"], 6), r.get("ejecucion"), tol=1e-5)
        control("D1 SIAF", f"{a} entidades", len(e), r.get("n_entidades"), tol=0)
        control("D1 SIAF", f"{a} % que alcanzan su PIM", round((con_pim.rec >= con_pim.pim).mean(), 6),
                r.get("pct_alcanzan_pim"), tol=1e-4)
        print(f"  SIAF {a} ({nombre}) verificado", flush=True)


# ============================================================================= 2. RENAMU -> D2, D4
def leer_renamu():
    z = zipfile.ZipFile(sorted((RAW / "renamu").glob("*.zip"))[-1])
    n = [x for x in z.namelist() if x.lower().endswith(".csv") and "base" in x.lower()][0]
    df = pd.read_csv(z.open(n), sep=";", dtype=str, encoding="latin-1")
    df.columns = [c.strip().lstrip("﻿").lstrip("ï»¿").upper() for c in df.columns]
    df = df[df.TIPOMUNI.str.strip().isin(["1", "2"])].copy()
    df["ubigeo"] = df.UBIGEO.str.strip().str.zfill(6)
    df["categoria"] = df.ubigeo.map(cat_ubi).fillna("SIN")
    return df


def verificar_renamu():
    r = leer_renamu()
    control("RENAMU", "municipalidades (Tipomuni 1 y 2)", len(r), int(len(dim[dim.en_renamu])), tol=0)
    d2 = dash("dashboard_2_estructura_ingreso_gasto")
    z = lambda c: num(r[c]).fillna(0)  # noqa: E731
    formulas = {"3.2": (num(r.C96_1), num(r.C96) - z("C96_4")), "3.3": (num(r.C97_2), num(r.C97)),
                "3.4": (num(r.C96_1), num(r.C97_1)), "3.2b": (num(r.C96_3), num(r.C96) - z("C96_4"))}
    for ind, (nu, de) in formulas.items():
        v = (nu / de).where(de > 0)
        for c in CATS:
            m = v[(r.categoria == c) & v.notna()]
            p = d2["indicadores"][ind]["por_cat"][c]
            control("D2 RENAMU", f"{ind} cat {c} n", len(m), p.get("n"), tol=0)
            control("D2 RENAMU", f"{ind} cat {c} mediana", round(float(m.median()), 6) if len(m) else None, p.get("A"), tol=1e-5)
    d4 = dash("dashboard_4_capacidad_tributaria")
    practicas = {"usa_srtm": num(r.P16_5) == 5, "personal_exclusivo": num(r.P32) == 1,
                 "area_coactiva": num(r.P33A).isin([1, 2]), "pago_linea": num(r.P31_3) == 3}
    pd4 = {p["practica"]: p for p in d4["practicas"] if p["fuente"] == "RENAMU"}
    for pr, serie in practicas.items():
        for c in CATS:
            s = serie[r.categoria == c]
            control("D4 capacidad", f"{pr} cat {c} % sí", round(float(s.mean()), 6), pd4[pr]["por_cat"][c]["pct_si"], tol=1e-5)
            control("D4 capacidad", f"{pr} cat {c} n", int(len(s)), pd4[pr]["por_cat"][c]["n"], tol=0)
    return r


# ============================================================================= 3. SISMEPRE 3.5 -> D3, D5
def cobranza_independiente():
    e = pd.read_csv(RAW / "sismepre" / "rentas_esat_estadistica_atm.csv", dtype=str, encoding="latin-1")
    f = pd.read_csv(RAW / "sismepre" / "rentas_formulario.csv", dtype=str, encoding="latin-1")
    f["form"] = f.ABREVIATURA.fillna("").str.extract(r"(?i)(?<![0-9A-Za-z])(3[ABCD])(?![0-9A-Za-z])", expand=False).str.upper()
    for c in ("ANO_APLICACION", "PERIODO", "FORMULARIO_ID"):
        e[c], f[c] = num(e[c]), num(f[c])
    f = f.drop_duplicates(["ANO_APLICACION", "PERIODO", "FORMULARIO_ID"])
    e = e.merge(f[["ANO_APLICACION", "PERIODO", "FORMULARIO_ID", "form"]], how="left")
    e0 = e[e.FORMULARIO_ID == 0]                     # esquema antiguo: una fila con emisión y recaudación
    e = pd.concat([e[e.FORMULARIO_ID != 0], e0.assign(form="3A"), e0.assign(form="3B")], ignore_index=True)
    e["anio"], e["mes"] = num(e.ANO_ESTADISTICA), num(e.MES_ESTADISTICA)
    e = e[e.form.isin(["3A", "3B"]) & e.mes.between(1, 13) & e.SEC_EJEC.notna() & e.anio.between(2009, ANIO_ACTUAL)]
    montos = {"emision": "MON_EMISIONPREDIAL_AFECTO", "rao": "MON_RECAUDACTUAL_ORDIN", "rac": "MON_RECAUDACTUAL_COAC",
              "rno": "MON_RECAUDANTER_ORDI", "rnc": "MON_RECAUDANTER_COAC"}
    for k, c in montos.items():
        e[k] = num(e[c])
    e = e[~(e[list(montos)].fillna(0) == 0).all(axis=1)]
    e["sec"] = e.SEC_EJEC.str.strip()
    e = e.sort_values(["ANO_APLICACION", "PERIODO"]).drop_duplicates(["sec", "anio", "mes", "form"], keep="last")
    m13 = e[e.mes == 13].groupby(["sec", "anio", "form"])[["emision", "rao"]].first()
    s12 = e[e.mes <= 12].groupby(["sec", "anio", "form"]).agg(emision=("emision", "sum"), rao=("rao", lambda s: s.sum(min_count=1)),
                                                              n=("mes", "nunique"))
    j = m13.join(s12, how="outer", lsuffix="_13", rsuffix="_12").reset_index()
    a = j[j.form == "3A"].set_index(["sec", "anio"])
    em = a.emision_13.where(a.emision_13.notna(), a.emision_12.where(a.n == 12))
    b = j[j.form == "3B"].set_index(["sec", "anio"])
    usa = b.n.notna() & ((b.n == 12) | (b.index.get_level_values("anio") >= ANIO_ACTUAL))
    rec = b.rao_12.where(usa, b.rao_13.where(b.rao_13.notna(), b.rao_12.where(b.n == 12)))
    t = pd.concat([em.rename("emision"), rec.rename("rec")], axis=1).reset_index()
    t["valor"] = (t.rec / t.emision).where((t.emision > 0) & t.rec.notna())
    t["valido"] = t.valor.notna() & (t.valor <= REGLAS["umbrales"]["cobranza_max"])
    t["categoria"] = t.sec.map(categoria)
    t["ubigeo"] = t.sec.map(ubi_sec)
    return t


def verificar_cobranza():
    t = cobranza_independiente()
    d3 = dash("dashboard_3_cobranza_predial")
    for a in d3["anios"]:
        ta = t[(t.anio == a) & t.valido]
        for c in CATS + ["TOTAL"]:
            m = ta[ta.categoria.isin(CATS)] if c == "TOTAL" else ta[ta.categoria == c]
            p = d3["por_anio"][str(a)][c]
            control("D3 cobranza 3.5", f"{a} cat {c} n", len(m), p.get("n"), tol=0)
            control("D3 cobranza 3.5", f"{a} cat {c} mediana", round(float(m.valor.median()), 6) if len(m) else None,
                    p.get("A"), tol=1e-5)
    # D5: terciles (índice 3.9 de gold; cobranza independiente)
    cap = pd.read_parquet(GOLD / "fact_capacidad_muni")[["ubigeo", "indice"]]
    d5 = dash("dashboard_5_capacidad_cobranza")
    for a in d5["anios"]:
        x = t[(t.anio == a) & t.valido & t.categoria.isin(list("ABCDE"))].merge(cap, on="ubigeo").dropna(subset=["indice"])
        for g in ["A-E", "A", "B", "C", "D", "E"]:
            y = x if g == "A-E" else x[x.categoria == g]
            y = y.sort_values(["indice", "ubigeo"]).reset_index(drop=True)
            n = len(y)
            if n == 0:
                continue
            tam = [n // 3 + (1 if i < n % 3 else 0) for i in range(3)]       # igual que ntile(3) de Spark
            lim = np.cumsum([0] + tam)
            for i, k in enumerate(["bajo", "medio", "alto"]):
                seg = y.iloc[lim[i]:lim[i + 1]]
                if len(seg) == 0:                  # grupo con 1-2 municipalidades: ese tercil no existe
                    control("D5 terciles 3.8", f"{a} {g} {k} vacío", 0, len(d5["terciles"][str(a)][g].get(k, {})), tol=0)
                    continue
                p = d5["terciles"][str(a)][g].get(k, {})
                control("D5 terciles 3.8", f"{a} {g} {k} n", len(seg), p.get("n"), tol=0)
                control("D5 terciles 3.8", f"{a} {g} {k} mediana", round(float(seg.valor.median()), 6) if len(seg) else None,
                        p.get("mediana"), tol=1e-5)


# ============================================================================= 4. Categorías y calidad -> D6
def verificar_categorias():
    d6 = dash("dashboard_6_calidad_datos")
    cb = d6["cobertura"]
    control("D6 calidad", "suma de categorías = total RENAMU", sum(cb["por_categoria"].values()), cb["renamu_total"], tol=0)
    ren = dim[dim.en_renamu]
    control("D6 calidad", "con categoría A-G", int(ren.categoria.isin(CATS).sum()), cb["renamu_con_categoria"], tol=0)
    ee = pd.read_csv(RAW / "sismepre" / "rentas_entidad_estado.csv", dtype=str, encoding="latin-1")
    ee["anio"] = num(ee.ANO_APLICACION)
    ee = ee[(ee.anio >= REGLAS["categoria"]["sismepre_desde"]) & ee.CLASIFICACION.str.strip().str.upper().isin(CATS)]
    ee = ee.sort_values(["anio", "PERIODO"]).drop_duplicates("SEC_EJEC", keep="last")
    sis = dict(zip(ee.SEC_EJEC.str.strip(), ee.CLASIFICACION.str.strip().str.upper()))
    r = ren[ren.sec_ejec.notna()]
    control("D6 calidad", "categoría desde SISMEPRE (>= 2024)", int(r.sec_ejec.map(sis).notna().sum()),
            cb["por_fuente"].get("SISMEPRE"), tol=0)
    coinciden = r[r.sec_ejec.map(sis).notna()]
    control("D6 calidad", "categoría SISMEPRE = categoría asignada", int((coinciden.sec_ejec.map(sis) == coinciden.categoria).sum()),
            len(coinciden), tol=0)


# ============================================================================= 5. HTML = JSON
def verificar_html():
    for j in sorted(DASH.glob("dashboard_*.json")):
        h = j.with_suffix(".html")
        if not h.exists():
            control("HTML", f"{h.name} existe", 1, 0, tol=0)
            continue
        emb = re.search(r"const D=(\{.*?\});\s*const fmtPct", h.read_text(encoding="utf-8"), re.S)
        control("HTML", f"{h.name} muestra exactamente {j.name}", 1,
                1 if emb and json.loads(emb.group(1)) == json.loads(j.read_text(encoding="utf-8")) else 0, tol=0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true")
    a = ap.parse_args()
    anios = sorted({2009, 2021, 2025, ANIO_ACTUAL}) if a.rapido else list(range(2009, ANIO_ACTUAL + 1))
    print("1/5 SIAF…", flush=True); verificar_siaf(anios)
    print("2/5 RENAMU…", flush=True); verificar_renamu()
    print("3/5 SISMEPRE (3.5 y terciles)…", flush=True); verificar_cobranza()
    print("4/5 Categorías…", flush=True); verificar_categorias()
    print("5/5 HTML…", flush=True); verificar_html()
    df = pd.DataFrame(resultados)
    df.to_csv(RAIZ / "data" / "audit" / "verificacion_cifras.csv", index=False, encoding="utf-8")
    malos = df[df.estado != "OK"]
    print(df.groupby(["grupo", "estado"]).size().unstack(fill_value=0).to_string())
    if len(malos):
        print("\nNO CUADRAN:"); print(malos.to_string(index=False))
    print(f"\n{len(df) - len(malos)} de {len(df)} controles cuadran.")
    return 1 if len(malos) else 0


if __name__ == "__main__":
    sys.exit(main())
