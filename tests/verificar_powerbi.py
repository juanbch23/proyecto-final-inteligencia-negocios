"""Verifica que el reporte de Power BI muestre exactamente las cifras de los dashboards HTML.

    python tests/verificar_powerbi.py          (con powerbi/Recaudacion_Municipal.pbip abierto y actualizado en Power BI Desktop)

Cómo funciona: consulta con DAX el modelo que Power BI Desktop tiene abierto (tests/consultar_powerbi.ps1) y
simula cada selección de los filtros de cada página (año, categoría, indicador, práctica, grupo, capa). Cada
resultado se compara con el JSON del dashboard HTML equivalente (notebooks/dashboards/dashboard_X.json), que a su
vez está verificado contra los CSV originales por tests/verificar_cifras.py. Así la cadena completa queda probada:
CSV originales = gold = dashboards HTML = Power BI.

Resultado: data/audit/verificacion_powerbi.csv (un control por fila) y código de salida 1 si algo no cuadra.
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DASH = os.path.join(RAIZ, "notebooks", "dashboards")
CATS = ["A", "B", "C", "D", "E", "F", "G"]
RESULTADOS = []


def dax(consulta: str) -> list[dict]:
    with tempfile.NamedTemporaryFile("w", suffix=".dax", delete=False, encoding="utf-8") as f:
        f.write(consulta)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            os.path.join(RAIZ, "tests", "consultar_powerbi.ps1"), "-archivo", f.name],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    finally:
        os.unlink(f.name)
    if r.returncode or not r.stdout.strip():
        raise RuntimeError(f"Error en la consulta DAX:\n{consulta}\n{r.stderr[-1500:]}")
    filas = json.loads(r.stdout)
    # nombres de columna: 'Tabla'[col] -> col ; [medida] -> medida
    return [{re.search(r"\[([^\]]+)\]$", k).group(1) if k.endswith("]") else k: v for k, v in fila.items()} for fila in filas]


def cargar(n):
    nombres = {1: "dashboard_1_estrategico_siaf", 2: "dashboard_2_estructura_ingreso_gasto", 3: "dashboard_3_cobranza_predial",
               4: "dashboard_4_capacidad_tributaria", 5: "dashboard_5_capacidad_cobranza", 6: "dashboard_6_calidad_datos"}
    with open(os.path.join(DASH, nombres[n] + ".json"), encoding="utf-8") as f:
        return json.load(f)


def igual(esperado, obtenido, tol_abs=1e-6, tol_rel=1e-6):
    if esperado is None or (isinstance(esperado, float) and math.isnan(esperado)):
        return obtenido is None
    if obtenido is None:
        return False
    if isinstance(esperado, str) or isinstance(obtenido, str):
        return str(esperado) == str(obtenido)
    return abs(float(esperado) - float(obtenido)) <= max(tol_abs, tol_rel * abs(float(esperado)))


def es_conteo(clave):
    return clave.endswith("|n") or clave.startswith("n puntos")


def control(dashboard, clave, esperado, obtenido, tol_abs=1e-6, tol_rel=1e-6):
    if es_conteo(clave):   # conteo: "sin filas" (vacío en Power BI) = 0 en el HTML
        esperado, obtenido = esperado or 0, obtenido or 0
    ok = igual(esperado, obtenido, tol_abs, tol_rel)
    RESULTADOS.append({"dashboard": dashboard, "control": clave, "html_json": esperado, "power_bi": obtenido,
                       "estado": "OK" if ok else "NO CUADRA"})


def por(filas, *claves):
    return {tuple(f.get(k) for k in claves) if len(claves) > 1 else f.get(claves[0]): f for f in filas}


# ============================================================================ D1
def d1():
    J = cargar(1)
    med = ['"pia", [D1 PIA]', '"pim", [D1 PIM]', '"rec", [D1 Recaudado]', '"ej", [D1 Ejecución]', '"alc", [D1 Alcanzan PIM]',
           '"n", [D1 Entidades]', '"rsf", [D1 Recaudado sin financiamiento]', '"psf", [D1 PIM sin financiamiento]',
           '"med", [D1 Mediana ejecución]']
    con_cat = por(dax(f"EVALUATE SUMMARIZECOLUMNS('Sel Año D1'[anio], 'Sel Categoría D1'[categoria], {', '.join(med)})"),
                  "anio", "categoria")
    todas = por(dax(f"EVALUATE SUMMARIZECOLUMNS('Sel Año D1'[anio], {', '.join(med)})"), "anio")
    # gráfico de barras por categoría (eje Cat A-G, año del filtro)
    eje = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D1'[anio], 'Cat A-G'[categoria], \"med\", [D1 Mediana ejecución])"),
              "anio", "categoria")
    # series por año (eje dim_anio, sin filtro de año) para cada categoría
    serie = por(dax("EVALUATE SUMMARIZECOLUMNS(dim_anio[anio], 'Sel Categoría D1'[categoria], \"ej\", [D1 Ejecución serie], "
                    "\"alc\", [D1 Alcanzan PIM serie], \"pim\", [D1 PIM serie], \"rec\", [D1 Recaudado serie])"), "anio", "categoria")
    mapa = {"pia": "pia", "pim": "pim", "rec": "recaudado", "ej": "ejecucion", "alc": "pct_alcanzan_pim", "n": "n_entidades",
            "rsf": "recaudado_sf", "psf": "pim_sf", "med": "mediana"}
    for a, cats in J["serie"].items():
        for c, v in cats.items():
            fila = todas.get(int(a)) if c == "TODAS" else con_cat.get((int(a), c), {})
            for k, jk in mapa.items():
                if jk not in v:
                    continue
                tol = 1.0 if k in ("pia", "pim", "rec", "rsf", "psf") else 1e-6
                control("D1", f"{a}|{c}|{jk}", v[jk], (fila or {}).get(k), tol_abs=tol)
            if c != "TODAS":
                s = serie.get((int(a), c), {})
                control("D1", f"serie {a}|{c}|ejecucion", v["ejecucion"], s.get("ej"))
                control("D1", f"serie {a}|{c}|pct_alcanzan_pim", v["pct_alcanzan_pim"], s.get("alc"))
            if c in CATS:
                control("D1", f"eje {a}|{c}|mediana", v.get("mediana"), eje.get((int(a), c), {}).get("med"))
    pp = por(dax("EVALUATE SUMMARIZECOLUMNS(dim_anio[anio], 'Sel Categoría D1'[categoria], \"r\", [D1 PIM/PIA serie])"), "anio", "categoria")
    pp_todas = por(dax("EVALUATE SUMMARIZECOLUMNS(dim_anio[anio], \"r\", [D1 PIM/PIA serie])"), "anio")
    for a, cats in J["serie"].items():
        for c, v in cats.items():
            f = pp_todas.get(int(a)) if c == "TODAS" else pp.get((int(a), c))
            control("D1", f"PIM/PIA {a}|{c}", v.get("pim_pia"), (f or {}).get("r"))
    defecto = [a for a in J["anios"] if not J["anios_info"][str(a)]["parcial"]][-1]
    control("D1", "año por defecto", defecto, dax("EVALUATE ROW(\"a\", [D1 Año])")[0]["a"])


# ============================================================================ D2
def d2():
    J = cargar(2)
    kpi = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Categoría'[categoria], " + ", ".join(
        f'"{i}|{c}", [D2 {i} {c}]' for i in ("3.2", "3.3", "3.4", "3.2b", "3.3b") for c in ("A", "C", "n")) + ")"), "categoria")
    for c in J["categorias"]:
        for i in ("3.2", "3.3", "3.4", "3.2b", "3.3b"):
            for campo in ("A", "C", "n"):
                control("D2", f"kpi {c}|{i}|{campo}", J["indicadores"][i]["por_cat"][c].get(campo), kpi.get(c, {}).get(f"{i}|{campo}"))
    graf = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Indicador D2'[indicador_id], 'Cat A-G'[categoria], "
                   "\"A\", [D2 Indicador A], \"C\", [D2 Indicador C], \"P\", [D2 Indicador P])"), "indicador_id", "categoria")
    tab = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Categoría'[categoria], 'Indicadores D2 filas'[indicador_id], \"n\", [D2 Fila n], "
                  "\"A\", [D2 Fila A], \"C\", [D2 Fila C], \"P\", [D2 Fila P], \"agregado\", [D2 Fila agregado])"),
              "categoria", "indicador_id")
    for i, I in J["indicadores"].items():
        for c in CATS:
            for campo in ("A", "C", "P"):
                control("D2", f"gráfico {i}|{c}|{campo}", I["por_cat"][c].get(campo), graf.get((i, c), {}).get(campo))
        for c in J["categorias"]:
            for campo in ("n", "A", "C", "P", "agregado"):
                control("D2", f"tabla {c}|{i}|{campo}", I["por_cat"][c].get(campo), tab.get((c, i), {}).get(campo))
    comp = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Categoría filas'[categoria], mart_composicion[componente], "
                   "\"ingreso\", [D2 % ingreso], \"gasto\", [D2 % gasto])"), "categoria", "componente")
    for tipo in ("ingreso", "gasto"):
        for c, d in J["composicion"][tipo]["por_cat"].items():
            if c not in CATS + ["TOTAL"]:
                continue
            for co, v in d.items():
                control("D2", f"composición {tipo}|{c}|{co}", v, comp.get((c, co), {}).get(tipo))
    ag = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Categoría'[categoria], " + ", ".join(
        f'"{i}", [D2 {i} agregado]' for i in ("3.2", "3.2b", "3.3", "3.3b", "3.4")) + ")"), "categoria")
    for c in J["categorias"]:
        for i in ("3.2", "3.2b", "3.3", "3.3b", "3.4"):
            control("D2", f"tarjeta agregado {c}|{i}", J["indicadores"][i]["por_cat"][c].get("agregado"), ag.get(c, {}).get(i))
    control("D2", "indicador por defecto", J["indicadores"]["3.2"]["por_cat"]["TOTAL"]["A"],
            dax("EVALUATE ROW(\"a\", [D2 Indicador A])")[0]["a"])


# ============================================================================ D3
def d3():
    J = cargar(3)
    campos = ["n", "A", "C", "P", "agregado", "latencia", "p25", "p75", "pct_verde", "pct_ambar", "pct_rojo"]
    med = [f'"{c}", [D3 {c}]' for c in campos] + ['"reportan", [D3 Reportan]', '"exc", [D3 Excluidas mayor 150]',
                                                  '"sin", [D3 Sin emisión]', '"munis", [D3 Municipalidades]']
    kpi = por(dax(f"EVALUATE SUMMARIZECOLUMNS('Sel Año D3'[anio], 'Sel Categoría'[categoria], {', '.join(med)})"), "anio", "categoria")
    eje = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D3'[anio], 'Cat A-G'[categoria], "
                  + ", ".join(f'"{c}", [D3 {c}]' for c in ("A", "C", "P", "p25", "p75", "pct_verde", "pct_ambar", "pct_rojo")) + ")"),
              "anio", "categoria")
    serie = por(dax("EVALUATE SUMMARIZECOLUMNS(dim_anio[anio], 'Cat A-G'[categoria], \"A\", [D3 A serie])"), "anio", "categoria")
    tabla = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D3'[anio], 'Sel Categoría filas'[etiqueta], 'Sel Categoría filas'[categoria], "
                    "\"n\", [D3 n], \"A\", [D3 A], \"munis\", [D3 Municipalidades], \"reportan\", [D3 Reportan])"), "anio", "categoria")
    for a, P in J["por_anio"].items():
        for c, v in P.items():
            k = kpi.get((int(a), c), {})
            for campo in campos:
                control("D3", f"{a}|{c}|{campo}", v.get(campo), k.get(campo))
            control("D3", f"{a}|{c}|reportan", v["reportan"], k.get("reportan"))
            control("D3", f"{a}|{c}|excluidas_mayor_150", v["excluidas_mayor_150"], k.get("exc"))
            control("D3", f"{a}|{c}|sin_emision", v["sin_emision"], k.get("sin"))
            control("D3", f"{a}|{c}|municipalidades", v["municipalidades_categoria"], k.get("munis"))
            t = tabla.get((int(a), c), {})
            control("D3", f"tabla {a}|{c}|A", v.get("A"), t.get("A"))
            control("D3", f"tabla {a}|{c}|reportan", v["reportan"], t.get("reportan"))
            if c in CATS:
                for campo in ("A", "C", "P", "p25", "p75", "pct_verde", "pct_ambar", "pct_rojo"):
                    control("D3", f"eje {a}|{c}|{campo}", v.get(campo), eje.get((int(a), c), {}).get(campo))
                control("D3", f"serie {a}|{c}|A", v.get("A"), serie.get((int(a), c), {}).get("A"))
    ppt = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D3'[anio], 'Sel Categoría'[categoria], \"p10\", [D3 p10], \"p90\", [D3 p90], "
                  "\"meta\", [D3 Meta C kpi], \"lat\", [D3 Latencia kpi])"), "anio", "categoria")
    for a, P in J["por_anio"].items():
        lats = [P[c].get("latencia") for c in CATS if c in P and P[c].get("latencia") is not None]
        for c, v in P.items():
            k = ppt.get((int(a), c), {})
            control("D3", f"tarjeta {a}|{c}|p10", v.get("p10"), k.get("p10"))
            control("D3", f"tarjeta {a}|{c}|p90", v.get("p90"), k.get("p90"))
            if c == "TOTAL":
                meta = None if v.get("A") is None else v["A"] + 0.5 * (v["P"] - v["A"])
                control("D3", f"tarjeta {a}|TOTAL|meta nacional", meta, k.get("meta"))
                control("D3", f"tarjeta {a}|TOTAL|mayor latencia", max(lats) if lats else None, k.get("lat"))
            else:
                control("D3", f"tarjeta {a}|{c}|meta", v.get("C"), k.get("meta"))
                control("D3", f"tarjeta {a}|{c}|latencia", v.get("latencia"), k.get("lat"))
    defecto = 2021 if 2021 in J["anios"] else [a for a in J["anios"] if not J["anios_info"][str(a)]["parcial"]][-1]
    control("D3", "año por defecto", defecto, dax("EVALUATE ROW(\"a\", [D3 Año])")[0]["a"])


# ============================================================================ D4
def d4():
    J = cargar(4)
    ind = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Categoría'[categoria], " + ", ".join(
        f'"{i}|{c}", [D4 {i} {c}]' for i in ("3.9", "3.9a", "3.9b") for c in ("A", "n")) + ")"), "categoria")
    eje = por(dax("EVALUATE SUMMARIZECOLUMNS('Cat A-G'[categoria], " + ", ".join(
        f'"{i}", [D4 {i} A]' for i in ("3.9", "3.9a", "3.9b")) + ")"), "categoria")
    for i, X in J["indices"].items():
        for c, v in X.items():
            for campo in ("A", "n"):
                control("D4", f"índice {c}|{i}|{campo}", v.get(campo), ind.get(c, {}).get(f"{i}|{campo}"))
            if c in CATS:
                control("D4", f"eje {c}|{i}|A", v.get("A"), eje.get(c, {}).get(i))
    pr = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Práctica D4'[fuente], 'Sel Práctica D4'[practica], 'Sel Categoría'[categoria], "
                 "\"pct\", [D4 Práctica pct_si], \"n\", [D4 Práctica n])"), "fuente", "practica", "categoria")
    mapa = por(dax("EVALUATE SUMMARIZECOLUMNS('Prácticas filas'[fuente], 'Prácticas filas'[practica], 'Cat A-G'[categoria], "
                   "\"pct\", [D4 Práctica pct_si])"), "fuente", "practica", "categoria")
    for p in J["practicas"]:
        for c, v in p["por_cat"].items():
            k = pr.get((p["fuente"], p["practica"], c), {})
            control("D4", f"práctica {p['fuente']}·{p['practica']}|{c}|pct_si", v["pct_si"], k.get("pct"))
            control("D4", f"práctica {p['fuente']}·{p['practica']}|{c}|n", v["n"], k.get("n"))
            if c in CATS:
                control("D4", f"mapa {p['fuente']}·{p['practica']}|{c}", v["pct_si"],
                        mapa.get((p["fuente"], p["practica"], c), {}).get("pct"))
    tj = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Categoría'[categoria], " + ", ".join(
        f'"{p}", [D4 % {p}]' for p in ("usa_srtm", "tiene_sist_renta", "personal_exclusivo", "area_coactiva", "pago_linea"))
        + ", \"n\", [D4 n RENAMU])"), "categoria")
    for p in J["practicas"]:
        if p["fuente"] != "RENAMU":
            continue
        for c, v in p["por_cat"].items():
            control("D4", f"tarjeta {p['practica']}|{c}", v["pct_si"], tj.get(c, {}).get(p["practica"]))
            if p["practica"] == "usa_srtm":
                control("D4", f"tarjeta n RENAMU|{c}", v["n"], tj.get(c, {}).get("n"))
    control("D4", "n.º de prácticas", len(J["practicas"]), dax("EVALUATE ROW(\"n\", COUNTROWS('Sel Práctica D4'))")[0]["n"])


# ============================================================================ D5
def d5():
    J = cargar(5)
    ter = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D5'[anio], 'Sel Grupo D5'[grupo], Tercil[nivel], \"mediana\", [D5 Mediana tercil], "
                  "\"n\", [D5 n tercil], \"imin\", [D5 Índice mín tercil], \"imax\", [D5 Índice máx tercil])"), "anio", "grupo", "nivel")
    kpi = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D5'[anio], 'Sel Grupo D5'[grupo], " + ", ".join(
        f'"{m}|{nv}", [D5 {m} {nv}]' for m in ("Mediana", "n") for nv in ("bajo", "medio", "alto"))
        + ", \"rho\", [D5 rho A-E], \"nrho\", [D5 n A-E], \"rhoq\", [D5 rho con cuestionario], \"npts\", [D5 n puntos])"), "anio", "grupo")
    for a, G in J["terciles"].items():
        for g, T in G.items():
            k = kpi.get((int(a), g), {})
            for nv in ("bajo", "medio", "alto"):
                t = T.get(nv, {})
                f = ter.get((int(a), g, nv), {})
                control("D5", f"tercil {a}|{g}|{nv}|mediana", t.get("mediana"), f.get("mediana"))
                control("D5", f"tercil {a}|{g}|{nv}|n", t.get("n"), f.get("n"))
                control("D5", f"tercil {a}|{g}|{nv}|indice_min", t.get("indice_min"), f.get("imin"))
                control("D5", f"tercil {a}|{g}|{nv}|indice_max", t.get("indice_max"), f.get("imax"))
                control("D5", f"kpi {a}|{g}|{nv}|mediana", t.get("mediana"), k.get(f"Mediana|{nv}"))
                control("D5", f"kpi {a}|{g}|{nv}|n", t.get("n"), k.get(f"n|{nv}"))
            r = J["rho"].get(f"{a}|A-E", {})
            rq = J["rho"].get(f"{a}|A-E con cuestionario", {})
            control("D5", f"rho {a}|{g}", r.get("rho"), k.get("rho"))
            control("D5", f"n rho {a}|{g}", r.get("n"), k.get("nrho"))
            control("D5", f"rho cuestionario {a}|{g}", rq.get("rho"), k.get("rhoq"))
            control("D5", f"n puntos {a}|{g}", len(J["puntos"][a][g]), k.get("npts"))
    otros = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D5'[anio], 'Sel Indicador D5'[indicador_id], 'Sel Grupo D5'[grupo], "
                    "\"A\", [D5 Indicador mediana], \"n\", [D5 Indicador n])"), "anio", "indicador_id", "grupo")
    eje = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D5'[anio], 'Sel Indicador D5'[indicador_id], 'Cat A-G'[categoria], "
                  "\"A\", [D5 Indicador mediana])"), "anio", "indicador_id", "categoria")
    for a, O in J["otros"].items():
        for i, porcat in O.items():
            for g in J["grupos"]:
                kc = "TOTAL" if g == "A-E" else g
                f = otros.get((int(a), i, g), {})
                control("D5", f"{i} {a}|{g}|mediana", porcat[kc].get("A"), f.get("A"))
                control("D5", f"{i} {a}|{g}|n", porcat[kc].get("n") or None, f.get("n"))
            for c in CATS:
                control("D5", f"{i} eje {a}|{c}", porcat[c].get("A"), eje.get((int(a), i, c), {}).get("A"))
    tj = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D5'[anio], 'Sel Grupo D5'[grupo], " + ", ".join(
        f'"{i}|{c}", [D5 {i} {c}]' for i in ("3.6", "3.7") for c in ("A", "n", "agregado")) + ")"), "anio", "grupo")
    ej = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D5'[anio], 'Cat A-G'[categoria], \"a36\", [D5 3.6 A], \"a37\", [D5 3.7 A])"),
             "anio", "categoria")
    for a, O in J["otros"].items():
        for i in ("3.6", "3.7"):
            for g in J["grupos"]:
                kc = "TOTAL" if g == "A-E" else g
                for campo in ("A", "n", "agregado"):
                    esp = O[i][kc].get(campo)
                    control("D5", f"tarjeta {i} {a}|{g}|{campo}", (esp or None) if campo == "n" else esp,
                            tj.get((int(a), g), {}).get(f"{i}|{campo}"))
            for c in CATS[:5]:
                control("D5", f"gráfico {i} {a}|{c}", O[i][c].get("A"), ej.get((int(a), c), {}).get("a" + i.replace(".", "")))
    # puntos del gráfico de dispersión (año y grupo elegidos)
    pts = dax("EVALUATE SUMMARIZECOLUMNS('Sel Año D5'[anio], 'Sel Grupo D5'[grupo], fact_cobranza_capacidad_muni[ubigeo], "
              "\"x\", [D5 Punto índice], \"y\", [D5 Punto cobranza])")
    pbi = {}
    for p in pts:
        pbi.setdefault((p["anio"], p["grupo"]), Counter())[(round(p["x"], 3), round(p["y"], 4))] += 1
    for a, G in J["puntos"].items():
        for g, lista in G.items():
            esperado = Counter((round(x, 3), round(y, 4)) for x, y in lista)
            control("D5", f"puntos {a}|{g}", "iguales", "iguales" if esperado == pbi.get((int(a), g), Counter()) else "distintos")
    control("D5", "año por defecto", 2021 if "2021" in J["terciles"] else J["anios"][-1],
            dax("EVALUATE ROW(\"a\", [D5 Año])")[0]["a"])


# ============================================================================ D6
def d6():
    J = cargar(6)
    cb = J["cobertura"]
    k = dax("EVALUATE ROW(\"t\", [D6 RENAMU total], \"cc\", [D6 RENAMU con categoría], \"en\", [D6 RENAMU en SIAF], "
            "\"sin\", [D6 SIAF sin RENAMU], \"h\", [D6 Hallazgos], \"ult\", [D6 Última ingesta])")[0]
    control("D6", "renamu_total", cb["renamu_total"], k["t"])
    control("D6", "renamu_con_categoria", cb["renamu_con_categoria"], k["cc"])
    control("D6", "renamu_en_siaf", cb["renamu_en_siaf"], k["en"])
    control("D6", "siaf_sin_renamu", cb["siaf_sin_renamu"], k["sin"])
    control("D6", "hallazgos (todas las capas)", len(J["hallazgos"]), k["h"])
    control("D6", "resultado última ingesta", (J["ingesta"]["ejecucion"] or {}).get("resultado"), k["ult"])
    cat = por(dax("EVALUATE SUMMARIZECOLUMNS(dim_categoria[categoria], \"n\", [D6 Municipalidades RENAMU])"), "categoria")
    for c, n in cb["por_categoria"].items():
        control("D6", f"por_categoria {c}", n, cat.get(c, {}).get("n"))
    fu = por(dax("EVALUATE SUMMARIZECOLUMNS(dim_municipalidad[fuente_categoria], \"n\", [D6 Municipalidades RENAMU])"), "fuente_categoria")
    for f, n in cb["por_fuente"].items():
        control("D6", f"por_fuente {f}", n, fu.get(f, {}).get("n"))
    co = por(dax("EVALUATE SUMMARIZECOLUMNS(consistencia_predial[anio], \"n\", [D6 n consistencia], \"med\", [D6 Mediana SIAF/SISMEPRE], "
                 "\"p10\", [D6 % a 10%], \"medg\", [D6 Mediana SIAF/SISMEPRE (años completos)])"), "anio")
    for a, v in J["consistencia_predial"].items():
        f = co.get(int(a), {})
        control("D6", f"consistencia {a}|n", v["n"], f.get("n"))
        control("D6", f"consistencia {a}|mediana", v["mediana"], f.get("med"))
        control("D6", f"consistencia {a}|pct_dentro_10", v["pct_dentro_10"], f.get("p10"))
        control("D6", f"consistencia {a}|gráfico sin años parciales", None if v["parcial"] else v["mediana"], f.get("medg"))
    # --- lo que pide el prototipo (tarjetas, cruce ±5 % por categoría, origen por categoría, controles por fuente)
    co5 = por(dax("EVALUATE SUMMARIZECOLUMNS(consistencia_predial[anio], \"p5\", [D6 % a 5%])"), "anio")
    for a, v in J["consistencia_predial"].items():
        control("D6", f"consistencia {a}|pct_dentro_5", v["pct_dentro_5"], co5.get(int(a), {}).get("p5"))
    q = J["calidad"]
    k2 = dax("EVALUATE ROW(\"r\", [D6 Rutas coinciden], \"ri\", [D6 Rutas iguales], \"rc\", [D6 Rutas comparadas], "
             "\"c\", [D6 SISMEPRE filas en cero], \"b\", [D6 RENAMU celdas en blanco], \"tot\", [D6 Controles total])")[0]
    control("D6", "tarjeta rutas que coinciden", q["rutas_coinciden"], k2["r"], tol_abs=1e-4)
    control("D6", "tarjeta rutas: iguales", q["rutas_iguales"], k2["ri"])
    control("D6", "tarjeta rutas: comparadas", q["rutas_comparadas"], k2["rc"])
    control("D6", "tarjeta SISMEPRE filas en cero", q["sismepre_filas_cero"], k2["c"], tol_abs=1e-4)
    control("D6", "tarjeta RENAMU celdas en blanco", q["renamu_celdas_blanco"], k2["b"], tol_abs=1e-4)
    control("D6", "controles: total", sum(sum(e.values()) for e in J["controles_por_fuente"].values()), k2["tot"])
    cr = J["cruce_sismepre_siaf"]
    sel = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Categoría'[categoria], \"n\", [D6 Cruce n], \"p5\", [D6 Cruce % a 5%], "
                  "\"med\", [D6 Cruce mediana], \"txt\", [D6 Txt cruce valor])"), "categoria")
    for c in ["TOTAL"] + list("ABCDEFG"):
        f, v = sel.get(c, {}), cr[c]
        control("D6", f"cruce {cr['anio']} {c}|n", v["n"], f.get("n"))
        control("D6", f"cruce {cr['anio']} {c}|pct_dentro_5", v["pct_dentro_5"], f.get("p5"))
        control("D6", f"cruce {cr['anio']} {c}|mediana", v["mediana"], f.get("med"))
        control("D6", f"cruce {cr['anio']} {c}|tarjeta sin dato", v["n"] == 0, f.get("txt") == "sin dato")
    org = por(dax("EVALUATE SUMMARIZECOLUMNS('Sel Categoría'[categoria], dim_municipalidad[fuente_categoria], "
                  "\"n\", [D6 Municipalidades por origen])"), "categoria", "fuente_categoria")
    esperado = {("TOTAL", f): n for f, n in cb["por_fuente"].items()}
    for c, d in cb["por_fuente_categoria"].items():
        esperado.update({(c, f): n for f, n in d.items()})
    for (c, f), n in esperado.items():
        control("D6", f"origen categoría {c}|{f}", n, org.get((c, f), {}).get("n"))
    control("D6", "origen categoría: celdas con dato", len(esperado), len([r for r in org.values() if r.get("n")]))
    for c in ["TOTAL"] + list("ABCDEFG"):
        r = por(dax(f"EVALUATE CALCULATETABLE(SUMMARIZECOLUMNS(dim_categoria[categoria], \"e\", [D6 Municipalidades elegida], "
                    f"\"o\", [D6 Municipalidades otras]), 'Sel Categoría'[categoria] = \"{c}\")"), "categoria")
        for k, n in cb["por_categoria"].items():
            e = n if c in ("TOTAL", k) else None
            o = None if c in ("TOTAL", k) else n
            control("D6", f"gráfico categorías sel={c} {k}|elegida", e, r.get(k, {}).get("e"))
            control("D6", f"gráfico categorías sel={c} {k}|otras", o, r.get(k, {}).get("o"))
    fu = por(dax("EVALUATE SUMMARIZECOLUMNS(dq_checks[fuente], dq_checks[estado], \"n\", [D6 Controles])"), "fuente", "estado")
    for f, estados in J["controles_por_fuente"].items():
        for e, n in estados.items():
            control("D6", f"controles por fuente {f}|{e}", n, fu.get((f, e), {}).get("n"))
    control("D6", "controles por fuente: celdas", sum(len(e) for e in J["controles_por_fuente"].values()), len(fu))
    dq = por(dax("EVALUATE SUMMARIZECOLUMNS(dq_checks[capa], dq_checks[estado], \"n\", [D6 Controles])"), "capa", "estado")
    for capa, estados in J["resumen_dq"].items():
        for e, n in estados.items():
            control("D6", f"controles {capa}|{e}", n, dq.get((capa, e), {}).get("n"))
    control("D6", "controles (total último estado)", sum(sum(e.values()) for e in J["resumen_dq"].values()),
            dax("EVALUATE ROW(\"n\", [D6 Controles])")[0]["n"])
    h = por(dax("EVALUATE SUMMARIZECOLUMNS(hallazgos[capa], hallazgos[objeto], hallazgos[control], hallazgos[estado], "
                "\"n\", COUNTROWS(hallazgos))"), "capa", "objeto", "control")
    for x in J["hallazgos"]:
        control("D6", f"hallazgo {x['capa']}|{x['objeto']}|{x['control']}", x["estado"],
                h.get((x["capa"], x["objeto"], x["control"]), {}).get("estado"))
    for capa in J["resumen_dq"]:
        n = len([x for x in J["hallazgos"] if x["capa"] == capa])
        r = dax(f"EVALUATE ROW(\"n\", CALCULATE([D6 Hallazgos], hallazgos[capa] = \"{capa}\"))")[0]["n"]
        control("D6", f"hallazgos filtro capa={capa}", n, r)
    ctrl = por(dax("EVALUATE SELECTCOLUMNS(controles_documento, \"clave\", controles_documento[clave], \"obs\", controles_documento[observado], "
                   "\"ref\", controles_documento[referencia_documento], \"estado\", controles_documento[estado])"), "clave")
    for x in J["controles"]:
        f = ctrl.get(x["clave"], {})
        control("D6", f"documento {x['clave']}|observado", x["observado"], f.get("obs"), tol_abs=1e-4)
        control("D6", f"documento {x['clave']}|referencia", x["referencia_documento"], f.get("ref"), tol_abs=1e-4)
        control("D6", f"documento {x['clave']}|estado", x["estado"], f.get("estado"))
    arch = por(dax("EVALUATE SELECTCOLUMNS(ingesta_ultima, \"fuente\", ingesta_ultima[fuente], \"archivo\", ingesta_ultima[archivo], "
                   "\"estado\", ingesta_ultima[estado], \"MB\", ingesta_ultima[MB], \"filas\", ingesta_ultima[filas], "
                   "\"segundos\", ingesta_ultima[segundos])"), "fuente", "archivo")
    control("D6", "ingesta: n.º de archivos", len(J["ingesta"]["archivos"]), len(arch))
    for x in J["ingesta"]["archivos"]:
        f = arch.get((x["fuente"], x["archivo"]), {})
        control("D6", f"ingesta {x['archivo']}|estado", x["estado"], f.get("estado"))
        control("D6", f"ingesta {x['archivo']}|filas", x["filas"], f.get("filas"))
        control("D6", f"ingesta {x['archivo']}|segundos", x["segundos"], f.get("segundos"))
        control("D6", f"ingesta {x['archivo']}|MB", None if x["bytes"] is None else round(x["bytes"] / 1e6, 1), f.get("MB"), tol_abs=0.051)


def main():
    for f in (d1, d2, d3, d4, d5, d6):
        f()
    salida = os.path.join(RAIZ, "data", "audit", "verificacion_powerbi.csv")
    with open(salida, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["dashboard", "control", "html_json", "power_bi", "estado"])
        w.writeheader()
        w.writerows(RESULTADOS)
    malos = [r for r in RESULTADOS if r["estado"] != "OK"]
    for d in ("D1", "D2", "D3", "D4", "D5", "D6"):
        rs = [r for r in RESULTADOS if r["dashboard"] == d]
        print(f"{d}: {sum(r['estado'] == 'OK' for r in rs)}/{len(rs)} OK")
    print(f"TOTAL: {len(RESULTADOS) - len(malos)}/{len(RESULTADOS)} controles cuadran · detalle en {os.path.relpath(salida, RAIZ)}")
    for r in malos[:40]:
        print("  NO CUADRA", r["dashboard"], r["control"], "html:", r["html_json"], "power bi:", r["power_bi"])
    sys.exit(1 if malos else 0)


if __name__ == "__main__":
    main()
