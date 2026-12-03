"""Páginas PBIR del reporte (lo llama generar_powerbi.py). Mismo contenido y filtros que los 6 dashboards HTML."""
from __future__ import annotations

import hashlib
import json
import os
import shutil

AQUI = os.path.dirname(os.path.abspath(__file__))
NOMBRE = "Recaudacion_Municipal"
REPORTE = os.path.join(AQUI, f"{NOMBRE}.Report")
PAGES = os.path.join(REPORTE, "definition", "pages")
TEMA = "Fluent2-CY26SU08"
SCHEMA_V = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.7.0/schema.json"
SCHEMA_P = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json"

# paleta de los dashboards HTML
NAVY, SLATE, MUTED, BG, CARD, LINE = "#002147", "#4A5568", "#718096", "#F4F6F9", "#FFFFFF", "#E2E8F0"
VERDE, AMBAR, ROJO = "#1F7A4C", "#B7791F", "#B83227"
COL = {"A": "#002147", "B": "#2B6CB0", "C": "#38A169", "D": "#D69E2E", "E": "#DD6B20", "F": "#9F7AEA",
       "G": "#718096", "SIN": "#A0AEC0"}
FONT = "Segoe UI"
MEDIDAS: set[str] = set()
ANCHO = 1920          # diseño en 1920 px de ancho; Power BI usa 1280 (factor 2/3)


def S(v):
    return round(v * 2 / 3, 1)


# ------------------------------------------------------------------ expresiones PBIR
def lit(v):
    if isinstance(v, bool):
        v = "true" if v else "false"
    elif isinstance(v, (int, float)):
        v = f"{v}D"
    else:
        v = "'" + str(v).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": v}}}


def solid(c): return {"solid": {"color": lit(c)}}
def mref(e, p): return {"Measure": {"Expression": {"SourceRef": {"Entity": e}}, "Property": p}}
def cref(e, p): return {"Column": {"Expression": {"SourceRef": {"Entity": e}}, "Property": p}}
def props(d): return [{"properties": d}]


def partes(campo):
    e, p = campo[:-1].split("[", 1)
    return e, p


def campo_ref(campo):
    e, p = partes(campo)
    return mref(e, p) if (e == "_Medidas" and p in MEDIDAS) else cref(e, p)


def proj(campo, nombre=None):
    e, p = partes(campo)
    n = nombre or p
    return {"field": campo_ref(campo), "queryRef": f"{e}.{p}", "nativeQueryRef": n, "displayName": n}


def M(nombre):
    if nombre not in MEDIDAS:
        raise KeyError(f"medida inexistente: {nombre}")
    return f"_Medidas[{nombre}]"


class Pagina:
    def __init__(self, num, nombre, alto):
        self.pid = hashlib.md5(f"recaudacion-pagina-{num}".encode()).hexdigest()[:20]
        self.nombre, self.alto, self.visuales, self.z = nombre, alto, [], 1000

    def add(self, clave, tipo, x, y, w, h, query=None, objects=None, vco=None):
        vid = hashlib.md5(f"{self.pid}:{clave}".encode()).hexdigest()[:20]
        self.z += 100
        v = {"visualType": tipo}
        if query:
            v["query"] = query
        if objects:
            v["objects"] = objects
        v["visualContainerObjects"] = vco or vco_vacio()
        v["drillFilterOtherVisuals"] = True
        self.visuales.append({"$schema": SCHEMA_V, "name": vid,
                              "position": {"x": S(x), "y": S(y), "z": self.z, "width": S(w), "height": S(h),
                                           "tabOrder": self.z},
                              "visual": v})
        return vid

    def guardar(self):
        pdir = os.path.join(PAGES, self.pid)
        shutil.rmtree(pdir, ignore_errors=True)
        vdir = os.path.join(pdir, "visuals")
        os.makedirs(vdir)
        for d in self.visuales:
            os.makedirs(os.path.join(vdir, d["name"]))
            escribir_json(os.path.join(vdir, d["name"], "visual.json"), d)
        escribir_json(os.path.join(pdir, "page.json"),
                      {"$schema": SCHEMA_P, "name": self.pid, "displayName": self.nombre, "displayOption": "FitToWidth",
                       "height": S(self.alto), "width": S(ANCHO),
                       "objects": {"background": props({"color": solid(BG), "transparency": lit(0)})}})
        print("ok", self.nombre, len(self.visuales), "visuales")


def escribir_json(ruta, d):
    with open(ruta, "w", encoding="utf-8", newline="\n") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


# ------------------------------------------------------------------ piezas
def vco_vacio():
    return {"title": props({"show": lit(False)}), "subTitle": props({"show": lit(False)}),
            "background": props({"show": lit(False)}), "border": props({"show": lit(False)}),
            "dropShadow": props({"show": lit(False)}), "visualHeader": props({"show": lit(False)})}


def caja(pg, clave, x, y, w, h, color=CARD, borde=LINE, radio=8):
    obj = {"shape": props({"tileShape": lit("rectangle"), "roundEdge": lit(radio)}),
           "fill": [{"properties": {"fillColor": solid(color), "transparency": lit(0)}, "selector": {"id": "default"}}],
           "outline": props({"show": lit(bool(borde)), **({"lineColor": solid(borde), "weight": lit(1)} if borde else {})})}
    return pg.add(clave, "shape", x, y, w, h, objects=obj)


def texto(pg, clave, x, y, w, h, lineas, size=10, color="#1A202C", bold=False):
    if isinstance(lineas, str):
        lineas = [(lineas, size, color, bold)]
    parrafos = [{"textRuns": [{"value": t, "textStyle": {"fontFamily": FONT, "fontSize": f"{s}pt", "color": c,
                                                         **({"fontWeight": "bold"} if b else {})}}]}
                for t, s, c, b in lineas]
    return pg.add(clave, "textbox", x, y, w, h, objects={"general": props({"paragraphs": parrafos})})


def tarjeta(pg, clave, x, y, w, h, medida, size=20, color=NAVY, alinear="left"):
    obj = {"labels": props({"fontSize": lit(size), "fontFamily": lit(FONT), "labelDisplayUnits": lit(1),
                            "color": solid(color), "bold": lit(size >= 14)}),
           "categoryLabels": props({"show": lit(False)}), "wordWrap": props({"show": lit(True)})}
    return pg.add(clave, "card", x, y, w, h, query={"queryState": {"Values": {"projections": [proj(M(medida))]}}},
                  objects=obj)


def kpis(pg, y, lista):
    """lista = [(etiqueta, medida valor, medida o texto de detalle)]; detalle con '[' es medida."""
    n = len(lista)
    gap = 16
    w = (ANCHO - 60 - gap * (n - 1)) / n
    for i, (etq, valor, detalle) in enumerate(lista):
        x = 30 + i * (w + gap)
        caja(pg, f"k{i}_caja", x, y, w, ALTO_KPI)
        texto(pg, f"k{i}_etq", x + 8, y + 4, w - 16, 34, etq.upper(), 8, MUTED, True)
        tarjeta(pg, f"k{i}_valor", x + 2, y + 28, w - 4, 80, valor, size=17)
        if detalle and detalle.startswith("["):
            tarjeta(pg, f"k{i}_det", x + 2, y + 96, w - 4, 76, detalle[1:-1], size=8, color=SLATE)
        elif detalle:
            texto(pg, f"k{i}_det", x + 8, y + 114, w - 16, 50, detalle, 8, SLATE)


ALTO_KPI = 172


def encabezado(pg, num, titulo, subtitulo, slicers):
    caja(pg, "hdr", 30, 20, ANCHO - 60, 126, CARD, LINE, 8)
    caja(pg, "hdr_barra", 30, 20, 9, 126, NAVY, None, 0)
    ancho_txt = ANCHO - 120 - len(slicers) * 270
    texto(pg, "hdr_meta", 50, 22, ancho_txt, 36, f"Dashboard {num} de 6 · Recaudación municipal (SIAF + SISMEPRE + RENAMU) · datos: capa gold", 8, MUTED)
    texto(pg, "hdr_tit", 50, 44, ancho_txt, 60, titulo, 18, NAVY, True)
    texto(pg, "hdr_sub", 50, 96, ancho_txt, 50, subtitulo, 9, "#2D3748", True)
    x = ANCHO - 40 - len(slicers) * 270
    for campo, nombre, defecto in slicers:
        segmentador(pg, "f_" + nombre, x, 30, 260, 104, campo, nombre, defecto)
        x += 270


def contexto(pg, medida, y=146):
    tarjeta(pg, "contexto", 30, y, ANCHO - 60, 72, medida, size=9, color=AMBAR)


def filtro_defecto(campo, valor):
    """Selección inicial del segmentador (igual al valor por defecto del dashboard HTML)."""
    e, p = partes(campo)
    v = f"{valor}L" if isinstance(valor, int) else "'" + valor.replace("'", "''") + "'"
    return {"filter": {"Version": 2, "From": [{"Name": "t", "Entity": e, "Type": 0}],
                       "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}},
                                                                                   "Property": p}}],
                                                       "Values": [[{"Literal": {"Value": v}}]]}}}]}}


def segmentador(pg, clave, x, y, w, h, campo, nombre, defecto=None):
    obj = {"data": props({"mode": lit("Dropdown")}),
           "selection": props({"singleSelect": lit(True), "strictSingleSelect": lit(False),
                               "selectAllCheckboxEnabled": lit(False)}),
           "items": props({"textSize": lit(10), "fontFamily": lit(FONT), "fontColor": solid(NAVY),
                           "background": solid("#FFFFFF"), "outline": lit("Frame")}),
           "header": props({"show": lit(True), "text": lit(nombre), "textSize": lit(9), "fontColor": solid(SLATE),
                            "fontFamily": lit(FONT)})}
    if defecto is not None:
        obj["general"] = props({"filter": filtro_defecto(campo, defecto)})
    q = {"queryState": {"Values": {"projections": [dict(proj(campo, nombre), active=True)]}},
         "sortDefinition": {"sort": [{"field": campo_ref(campo), "direction": "Ascending"}]}}
    return pg.add(clave, "slicer", x, y, w, h, query=q, objects=obj)


def panel(pg, clave, x, y, w, h, titulo, nota=None, nota_medida=None):
    caja(pg, clave + "_panel", x, y, w, h)
    if isinstance(titulo, str):
        texto(pg, clave + "_tit", x + 10, y + 6, w - 20, 34, titulo, 11, NAVY, True)
    if nota:
        texto(pg, clave + "_nota", x + 10, y + h - 40, w - 20, 36, nota, 8, MUTED)
    if nota_medida:
        tarjeta(pg, clave + "_notam", x + 6, y + h - 62, w - 12, 62, nota_medida, size=8, color=MUTED)
    abajo = 64 if nota_medida else (44 if nota else 8)
    return x + 8, y + 42, w - 16, h - 42 - abajo


def ejes(categorico=True, valor=True):
    ca = {"show": lit(True), "fontSize": lit(9), "fontFamily": lit(FONT), "labelColor": solid(SLATE), "showAxisTitle": lit(False)}
    if categorico:
        ca["axisType"] = lit("Categorical")
    return {"categoryAxis": props(ca),
            "valueAxis": props({"show": lit(valor), "gridlineShow": lit(valor), "gridlineColor": solid("#EDF2F7"),
                                "fontSize": lit(8), "labelColor": solid(MUTED), "showAxisTitle": lit(False),
                                "labelDisplayUnits": lit(1)})}


def grafico(pg, clave, caja_xywh, tipo, categoria, medidas, nombres, colores=None, serie=None, colores_cat=None,
            etiquetas=True, leyenda=None, precision=None, y2=None, nombres_y2=None, colores_y2=None, color_etiquetas=SLATE):
    x, y, w, h = caja_xywh
    qs = {"Category": {"projections": [proj(categoria)]},
          "Y": {"projections": [proj(M(m), n) for m, n in zip(medidas, nombres)]}}
    if serie:
        qs["Series"] = {"projections": [proj(serie)]}
    if y2:
        qs["Y2"] = {"projections": [proj(M(m), n) for m, n in zip(y2, nombres_y2)]}
    q = {"queryState": qs, "sortDefinition": {"sort": [{"field": campo_ref(categoria), "direction": "Ascending"}]}}
    lab = {"show": lit(etiquetas), "fontSize": lit(8), "color": solid(color_etiquetas), "fontFamily": lit(FONT), "labelDisplayUnits": lit(1)}
    if precision is not None:
        lab["labelPrecision"] = lit(precision)
    ley = leyenda if leyenda is not None else (len(medidas) + len(y2 or []) > 1 or bool(serie))
    obj = {**ejes(valor=not etiquetas or tipo in ("lineChart", "lineClusteredColumnComboChart")), "labels": props(lab),
           "legend": props({"show": lit(ley), "position": lit("Top"), "fontSize": lit(8)})}
    dp = []
    for m, c in zip(medidas, colores or []):
        dp.append({"properties": {"fill": solid(c)}, "selector": {"metadata": f"_Medidas.{m}"}})
    for m, c in zip(y2 or [], colores_y2 or []):
        dp.append({"properties": {"fill": solid(c)}, "selector": {"metadata": f"_Medidas.{m}"}})
    if colores_cat:   # un color por valor de la categoría (o de la serie)
        e, p = partes(serie or categoria)
        for valor, c in colores_cat.items():
            dp.append({"properties": {"fill": solid(c)}, "selector": {"data": [{"scopeId": {"Comparison": {
                "ComparisonKind": 0, "Left": cref(e, p), "Right": {"Literal": {"Value": f"'{valor}'"}}}}}]}})
    if dp:
        obj["dataPoint"] = dp
    if tipo in ("lineChart", "lineClusteredColumnComboChart"):
        obj["lineStyles"] = props({"strokeWidth": lit(2), "showMarker": lit(True)})
    return pg.add(clave, tipo, x, y, w, h, query=q, objects=obj)


def tabla(pg, clave, caja_xywh, campos, nombres, size=9):
    x, y, w, h = caja_xywh
    proys = [proj(c if "[" in c else M(c), n) for c, n in zip(campos, nombres)]
    q = {"queryState": {"Values": {"projections": proys}}}
    obj = {"columnHeaders": props({"fontSize": lit(size), "fontFamily": lit(FONT), "fontColor": solid(NAVY),
                                   "backColor": solid("#EDF2F7"), "wordWrap": lit(True)}),
           "values": props({"fontSize": lit(size), "fontFamily": lit(FONT), "wordWrap": lit(True)}),
           "total": props({"totals": lit(False)}),
           "grid": props({"gridHorizontal": lit(True), "rowPadding": lit(2)})}
    return pg.add(clave, "tableEx", x, y, w, h, query=q, objects=obj)


def matriz(pg, clave, caja_xywh, filas, columnas, valores, nombres, nombre_filas=None, calor=False):
    x, y, w, h = caja_xywh
    q = {"queryState": {"Rows": {"projections": [proj(filas, nombre_filas)]}, "Columns": {"projections": [proj(columnas)]},
                        "Values": {"projections": [proj(M(v), n) for v, n in zip(valores, nombres)]}}}
    obj = {"columnHeaders": props({"fontSize": lit(9), "fontColor": solid(NAVY), "backColor": solid("#EDF2F7")}),
           "rowHeaders": props({"fontSize": lit(9), "wordWrap": lit(True)}),
           "values": props({"fontSize": lit(9)}),
           "subTotals": props({"rowSubtotals": lit(False), "columnSubtotals": lit(False)})}
    if calor:   # color de fondo según el valor (blanco = 0 %, azul = 100 %)
        e, p = partes(M(valores[0]))
        regla = {"FillRule": {"Input": mref(e, p), "FillRule": {"linearGradient2": {
            "min": {"color": {"Literal": {"Value": "'#FFFFFF'"}}, "value": {"Literal": {"Value": "0D"}}},
            "max": {"color": {"Literal": {"Value": "'#2B6CB0'"}}, "value": {"Literal": {"Value": "1D"}}},
            "nullColoringStrategy": {"strategy": {"Literal": {"Value": "'noColor'"}}}}}}}
        obj["values"] = [{"properties": {"fontSize": lit(9)}},
                         {"properties": {"backColor": {"solid": {"color": {"expr": regla}}}},
                          "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": f"{e}.{p}"}}]
    return pg.add(clave, "pivotTable", x, y, w, h, query=q, objects=obj)


def acciones(pg, y, items, fuente):
    caja(pg, "acc", 30, y, ANCHO - 60, 150)
    texto(pg, "acc_tit", 44, y + 8, 800, 32, "Acciones y decisiones que habilita", 11, NAVY, True)
    w = (ANCHO - 100) / len(items)
    for i, (a, b) in enumerate(items):
        texto(pg, f"acc_{i}", 44 + i * w, y + 44, w - 14, 100, [(a, 9, NAVY, True), (b, 8, SLATE, False)])
    texto(pg, "pie", 30, y + 156, ANCHO - 60, 36, "Fuente: " + fuente, 8, MUTED)


ANCHO_MEDIO = (ANCHO - 60 - 20) / 2
X1, X2 = 30, 30 + ANCHO_MEDIO + 20


TODAS = "Todas (A–G)"
DEF: dict = {}


def valores_por_defecto():
    """Selecciones iniciales de los filtros, con la misma regla que generar_dashboards.py."""
    import pandas as pd
    gold = os.path.join(os.path.dirname(AQUI), "data", "gold")
    ind = pd.read_parquet(os.path.join(gold, "dim_indicador")).set_index("indicador_id")
    DEF["ind_d2"] = "3.2 " + ind.loc["3.2", "nombre"]
    pr = pd.read_parquet(os.path.join(gold, "mart_practicas_capacidad"))
    pr = pr[pr.tipo_muni == "Todos"][["fuente", "etiqueta"]].drop_duplicates()
    primera = sorted(pr.itertuples(), key=lambda r: (r.fuente != "RENAMU", r.etiqueta))[0]
    DEF["practica"] = f"{primera.fuente} · {primera.etiqueta}"
    anios = sorted(int(a) for a in pd.read_parquet(os.path.join(gold, "mart_cobranza_capacidad")).anio.unique())
    DEF["anio_d5"] = 2021 if 2021 in anios else anios[-1]


# ================================================================== D1
def d1():
    pg = Pagina(1, "1 · Presupuesto vs recaudación", 1410)
    encabezado(pg, 1, "¿Se recauda lo que se presupuesta?",
               "Ejecución de ingresos (3.1) = MONTO_RECAUDADO / MONTO_PIM, municipalidades 2009–hoy",
               [("Sel Año D1[opcion]", "Año", "Último año completo"), ("Sel Categoría D1[categoria]", "Categoría (vacío = todas)", None)])
    contexto(pg, "D1 Contexto")
    kpis(pg, 220, [("Ejecución (recaudado / PIM)", "D1 Ejecución", "[D1 Txt ejecución]"),
                   ("Recaudado (millones S/)", "D1 Recaudado (millones)", "[D1 Txt recaudado]"),
                   ("PIM (millones S/)", "D1 PIM (millones)", "[D1 Txt PIM]"),
                   ("Brecha PIM − recaudado (M S/)", "D1 Brecha PIM - recaudado (millones)", "negativo = se recaudó más que el PIM"),
                   ("Alcanzan su PIM", "D1 Alcanzan PIM", "[D1 Txt entidades]"),
                   ("Ejecución mediana", "D1 Mediana ejecución", "meta 100 % (3.1)")])
    y1, y2, h = 407, 802, 380
    b = panel(pg, "g1", X1, y1, ANCHO_MEDIO, h, "Ejecución: recaudado / PIM (%)",
              "Línea roja = meta 100 % del PIM. El año en curso es parcial. Respeta el filtro de categoría.")
    grafico(pg, "g1", b, "lineChart", "dim_anio[anio]", ["D1 Ejecución serie", "D1 Meta 100%"], ["Ejecución", "Meta 100 %"],
            colores=[NAVY, ROJO], etiquetas=False)
    b = panel(pg, "g2", X2, y1, ANCHO_MEDIO, h, "PIM y recaudado (millones de S/)")
    grafico(pg, "g2", b, "clusteredColumnChart", "dim_anio[anio]", ["D1 PIM serie (millones)", "D1 Recaudado serie (millones)"],
            ["PIM", "Recaudado"], colores=["#A0AEC0", NAVY], etiquetas=False)
    b = panel(pg, "g3", X1, y2, ANCHO_MEDIO, h, "Ejecución mediana por categoría en el año elegido",
              "Mediana entre municipalidades de cada categoría (indicador 3.1).")
    grafico(pg, "g3", b, "clusteredColumnChart", "Cat A-G[categoria]", ["D1 Mediana ejecución"], ["Ejecución mediana"],
            colores_cat=COL, precision=1)
    b = panel(pg, "g4", X2, y2, ANCHO_MEDIO, h, "Municipalidades que alcanzan su PIM (%)",
              "Recaudado ≥ PIM, sobre las que tienen PIM.")
    grafico(pg, "g4", b, "clusteredColumnChart", "dim_anio[anio]", ["D1 Alcanzan PIM serie"], ["Alcanzan su PIM"],
            colores=["#2B6CB0"], etiquetas=False)
    acciones(pg, 1197, [("Marcar el quiebre de 2023", "Desde 2023 lo recaudado supera al PIM: no comparar años como equivalentes."),
                        ("Ordenar por brecha y ejecución", "Priorizar municipalidades con brecha grande en S/ y ejecución baja, dentro de su categoría."),
                        ("Leer el año en curso aparte", "El año actual se actualiza solo cada mes con el archivo Diario; es parcial."),
                        ("Semáforo con meta 100 % del PIM", "Indicador 3.1: verde si recauda al menos su PIM.")],
             "SIAF Ingreso (MEF), NIVEL_GOBIERNO = M sin mancomunidades; 2025–2026 archivo Diario.")
    pg.guardar()
    return pg.pid


# ================================================================== D2
def d2():
    pg = Pagina(2, "2 · Estructura de ingreso y gasto", 1410)
    encabezado(pg, 2, "¿Cómo se financian y en qué gastan?",
               "Indicadores 3.2 (autonomía), 3.3 (inversión) y 3.4 (cobertura del gasto corriente) · RENAMU 2022, finanzas 2021",
               [("Sel Categoría[etiqueta]", "Categoría", TODAS), ("Sel Indicador D2[etiqueta]", "Indicador del gráfico", DEF["ind_d2"])])
    contexto(pg, "D2 Contexto")
    kpis(pg, 220, [("3.2 Autonomía del ingreso", "D2 3.2 A", "[D2 Txt 3.2]"),
                   ("3.3 Inversión (gasto de capital)", "D2 3.3 A", "[D2 Txt 3.3]"),
                   ("3.4 Cobertura del gasto corriente", "D2 3.4 A", "[D2 Txt 3.4]"),
                   ("3.2b Dependencia de transferencias", "D2 3.2b A", "menor es mejor"),
                   ("3.3b Peso del personal", "D2 3.3b A", "menor es mejor")])
    y1, y2, h = 407, 802, 380
    b = panel(pg, "g1", X1, y1, ANCHO_MEDIO, h, "Indicador elegido por categoría: mediana (A), meta (C) y potencial (P)",
              nota_medida="D2 Fórmula")
    grafico(pg, "g1", b, "clusteredColumnChart", "Cat A-G[categoria]", ["D2 Indicador A", "D2 Indicador C", "D2 Indicador P"],
            ["Mediana (A)", "Meta (C)", "Potencial (P)"], colores=[NAVY, ROJO, "#38A169"], precision=1)
    b = panel(pg, "tb", X2, y1, ANCHO_MEDIO, h, "Indicadores 3.2 a 3.4 de la categoría elegida",
              "A = mediana · C = meta (A + ½(P − A)) · P = potencial (percentil 75, o 25 si menor es mejor) · agregado = Σ numerador / Σ denominador.")
    tabla(pg, "tb", b, ["Indicadores D2 filas[etiqueta]", "D2 Fila n", "D2 Fila A", "D2 Fila C", "D2 Fila P", "D2 Fila agregado"],
          ["Indicador", "n", "Mediana A", "Meta C", "Potencial P", "Agregado"])
    b = panel(pg, "g2", X1, y2, ANCHO_MEDIO, h, "¿De dónde vienen los ingresos? (% del ingreso total, agregado)")
    grafico(pg, "g2", b, "columnChart", "Sel Categoría filas[etiqueta]", ["D2 % ingreso"], ["% del ingreso"],
            serie="mart_composicion[componente]", etiquetas=False)
    b = panel(pg, "g3", X2, y2, ANCHO_MEDIO, h, "¿En qué se gasta? (% del gasto total, agregado)")
    grafico(pg, "g3", b, "columnChart", "Sel Categoría filas[etiqueta]", ["D2 % gasto"], ["% del gasto"],
            serie="mart_composicion[componente]", etiquetas=False)
    acciones(pg, 1197, [("Comparar autonomía dentro de la categoría", "La C (Lima) se financia sola; E, F y G dependen de transferencias."),
                        ("Cobertura del gasto corriente < 100 %", "Sus ingresos propios no pagan su gasto corriente: priorizar recaudación propia."),
                        ("Leer como foto de 2021", "RENAMU 2022 reporta finanzas de 2021: no es una serie."),
                        ("Cruzar con el predial (D3)", "La autonomía sube donde la cobranza predial es mejor.")],
             "RENAMU 2022 (INEI), módulo de finanzas, ejercicio 2021; categorías A–G (SISMEPRE + CSV).")
    pg.guardar()
    return pg.pid


# ================================================================== D3
def d3():
    pg = Pagina(3, "3 · Cobranza predial", 1810)
    encabezado(pg, 3, "¿Cuánto del predial emitido se cobra?",
               "Cobranza corriente del predial (3.5) = recaudación ordinaria del año / emisión afecta, por categoría",
               [("Sel Año D3[opcion]", "Año", "Último año completo"), ("Sel Categoría[etiqueta]", "Categoría", TODAS)])
    contexto(pg, "D3 Contexto")
    kpis(pg, 220, [("Cobranza mediana (A)", "D3 A", "[D3 Txt n]"),
                   ("Meta (C)", "D3 Meta tarjeta", "[D3 Txt meta]"),
                   ("Potencial (P)", "D3 P", "percentil 75 de la categoría"),
                   ("Cobranza agregada", "D3 agregado", "Σ cobrado / Σ emitido"),
                   ("Cobertura", "D3 Txt cobertura", "reportan a SISMEPRE / municipalidades"),
                   ("Excluidas > 150 %", "D3 Excluidas mayor 150", "emisión mal reportada; no entran")])
    y1, y2, y3, h = 407, 802, 1197, 380
    b = panel(pg, "g1", X1, y1, ANCHO_MEDIO, h, "Distribución de la cobranza por categoría (p25, mediana y p75)",
              "Municipalidades válidas (cobranza ≤ 150 %). F y G casi no reportan emisión.")
    grafico(pg, "g1", b, "clusteredColumnChart", "Cat A-G[categoria]", ["D3 p25", "D3 A", "D3 p75"],
            ["p25", "Mediana", "p75"], colores=["#90CDF4", NAVY, "#2B6CB0"], precision=0)
    b = panel(pg, "g2", X2, y1, ANCHO_MEDIO, h, "Mediana (A), meta (C) y potencial (P) por categoría")
    grafico(pg, "g2", b, "clusteredColumnChart", "Cat A-G[categoria]", ["D3 A", "D3 C", "D3 P"],
            ["Mediana (A)", "Meta (C)", "Potencial (P)"], colores=[NAVY, ROJO, "#38A169"], precision=0)
    b = panel(pg, "g3", X1, y2, ANCHO_MEDIO, h, "Semáforo por municipalidad (frente a la meta de su categoría)",
              "Verde: alcanza la meta C · ámbar: a menos de 10 % · rojo: más lejos.")
    grafico(pg, "g3", b, "columnChart", "Cat A-G[categoria]", ["D3 pct_verde", "D3 pct_ambar", "D3 pct_rojo"],
            ["Verde", "Ámbar", "Rojo"], colores=[VERDE, AMBAR, ROJO], precision=0, color_etiquetas="#FFFFFF")
    b = panel(pg, "g4", X2, y2, ANCHO_MEDIO, h, "Evolución de la mediana por categoría (todos los años)")
    grafico(pg, "g4", b, "lineChart", "dim_anio[anio]", ["D3 A serie"], ["Mediana"], serie="Cat A-G[categoria]",
            colores_cat=COL, etiquetas=False)
    b = panel(pg, "tb", X1, y3, ANCHO - 60, h, "Detalle por categoría")
    tabla(pg, "tb", b, ["Sel Categoría filas[etiqueta]", "D3 Municipalidades", "D3 Reportan", "D3 n", "D3 Excluidas mayor 150",
                        "D3 p25", "D3 A", "D3 P", "D3 C", "D3 agregado", "D3 latencia"],
          ["Categoría", "Municipalidades", "Reportan", "Válidas (n)", "Excluidas >150%", "p25", "Mediana A", "p75 = P",
           "Meta C", "Agregado", "Latencia"], size=10)
    acciones(pg, 1592, [("Priorizar categorías con mayor latencia", "La latencia mide cuánto falta para la meta C de la categoría."),
                        ("Revisar municipalidades en rojo", "Ordenarlas por brecha frente a la meta de su propia categoría."),
                        ("Corregir emisiones mal reportadas", "Las cobranzas > 150 % se excluyen: hay que pedir la emisión correcta."),
                        ("Ampliar el reporte a F y G", "Casi no reportan emisión predial: no se puede medir su cobranza.")],
             "SISMEPRE (MEF) rentas_esat_estadistica_atm: emisión = mes 13 del formulario 3A; recaudación = suma de meses del 3B (mes 13 si no hay los 12).")
    pg.guardar()
    return pg.pid


# ================================================================== D4
def d4():
    pg = Pagina(4, "4 · Capacidad tributaria", 1810)
    encabezado(pg, 4, "¿Qué capacidad de gestión tributaria hay?",
               "Índice de capacidad 3.9 = promedio del subíndice RENAMU (3.9a) y del cuestionario SISMEPRE (3.9b)",
               [("Sel Categoría[etiqueta]", "Categoría", TODAS), ("Sel Práctica D4[opcion]", "Práctica", DEF["practica"])])
    contexto(pg, "D4 Contexto")
    kpis(pg, 220, [("Índice 3.9 (mediana)", "D4 3.9 A", "0 a 1"),
                   ("Subíndice RENAMU 3.9a", "D4 3.9a A", "5 prácticas"),
                   ("Subíndice SISMEPRE 3.9b", "D4 3.9b A", "[D4 Txt 3.9b]"),
                   ("Práctica elegida (% que dice Sí)", "D4 Práctica pct_si", "[D4 Txt práctica]")])
    y1, y2, h = 407, 802, 380
    b = panel(pg, "g1", X1, y1, ANCHO_MEDIO, h, "% de municipalidades que tienen la práctica elegida",
              nota_medida="D4 Práctica elegida")
    grafico(pg, "g1", b, "clusteredColumnChart", "Cat A-G[categoria]", ["D4 Práctica pct_si"], ["% que dice Sí"],
            colores_cat=COL, precision=0)
    b = panel(pg, "g2", X2, y1, ANCHO_MEDIO, h, "Índice de capacidad 3.9 y sus subíndices (mediana por categoría)",
              "3.9 = promedio del subíndice RENAMU (5 prácticas) y del SISMEPRE (10 prácticas, si respondió ≥ 8).")
    grafico(pg, "g2", b, "clusteredColumnChart", "Cat A-G[categoria]", ["D4 3.9 A", "D4 3.9a A", "D4 3.9b A"],
            ["Índice 3.9", "RENAMU 3.9a", "SISMEPRE 3.9b"], colores=[NAVY, "#2B6CB0", "#38A169"])
    b = panel(pg, "g3", X1, y2, ANCHO - 60, 470, "Todas las prácticas por categoría (% que dice Sí)")
    matriz(pg, "g3", b, "Prácticas filas[opcion]", "Cat A-G[categoria]", ["D4 Práctica pct_si"], ["% Sí"],
           nombre_filas="Práctica", calor=True)
    acciones_y = 1617
    b = panel(pg, "tb", X1, 1287, ANCHO - 60, 320, "n por categoría")
    tabla(pg, "tb", b, ["Sel Categoría filas[etiqueta]", "D4 3.9a n", "D4 3.9b n", "D4 3.9 A", "D4 3.9a A", "D4 3.9b A"],
          ["Categoría", "RENAMU (n)", "Cuestionario SISMEPRE (n)", "Índice 3.9 mediana", "RENAMU 3.9a", "SISMEPRE 3.9b"])
    acciones(pg, acciones_y, [("Apoyo técnico en E, F y G", "Son las de menor índice: sin sistema de rentas ni personal dedicado."),
                              ("Impulsar SRTM y pago en línea", "Son las prácticas menos extendidas en todas las categorías."),
                              ("Reforzar fiscalización y cobranza coactiva", "Revisar las prácticas del cuestionario con menor % de Sí."),
                              ("Declarar siempre el n", "El cuestionario SISMEPRE solo lo responden municipalidades A–E.")],
             "RENAMU 2022 (P16_5, P17_7, P32, P33A, P31_3) y SISMEPRE rentas_respuestas (aplicación 2022).")
    pg.guardar()
    return pg.pid


# ================================================================== D5
def d5():
    pg = Pagina(5, "5 · Capacidad vs cobranza", 1410)
    encabezado(pg, 5, "¿La capacidad se asocia con la cobranza?",
               "Cobranza por tercil del índice 3.9 (3.8), peso del predial (3.6) y predial por trabajador (3.7)",
               [("Sel Año D5[anio]", "Año", DEF["anio_d5"]), ("Sel Grupo D5[etiqueta]", "Grupo", "A–E juntas"),
                ("Sel Indicador D5[etiqueta]", "Indicador analítico", "3.6 Peso del predial en lo recaudado")])
    contexto(pg, "D5 Contexto")
    kpis(pg, 220, [("Tercil bajo (cobranza mediana)", "D5 Mediana bajo", "[D5 Txt bajo]"),
                   ("Tercil medio", "D5 Mediana medio", "[D5 Txt medio]"),
                   ("Tercil alto", "D5 Mediana alto", "[D5 Txt alto]"),
                   ("Correlación (Spearman) A–E", "D5 rho A-E", "[D5 Txt rho]"),
                   ("Indicador analítico (mediana)", "D5 Indicador mediana", "[D5 Txt indicador]")])
    y1, y2, h = 407, 802, 380
    b = panel(pg, "g1", X1, y1, ANCHO_MEDIO, h, "Cobranza mediana por tercil del índice de capacidad (3.8)")
    grafico(pg, "g1", b, "clusteredColumnChart", "Tercil[nivel]", ["D5 Mediana tercil"], ["Cobranza mediana"],
            colores_cat={"bajo": ROJO, "medio": AMBAR, "alto": VERDE}, precision=1)
    b = panel(pg, "g2", X2, y1, ANCHO_MEDIO, h, "Índice de capacidad vs cobranza (cada punto, una municipalidad)",
              "Eje X = índice 3.9 · eje Y = cobranza 3.5 del año elegido.")
    x, y, w, hh = b
    pg.add("g2", "scatterChart", x, y, w, hh,
           query={"queryState": {"Category": {"projections": [proj("fact_cobranza_capacidad_muni[ubigeo]", "Ubigeo")]},
                                 "X": {"projections": [proj(M("D5 Punto índice"), "Índice 3.9")]},
                                 "Y": {"projections": [proj(M("D5 Punto cobranza"), "Cobranza")]}}},
           objects={**ejes(categorico=False), "dataPoint": props({"fill": solid(NAVY)}),
                    "categoryLabels": props({"show": lit(False)}), "legend": props({"show": lit(False)})})
    b = panel(pg, "g3", X1, y2, ANCHO_MEDIO, h, "Indicador analítico elegido · mediana por categoría",
              "3.6 = predial SISMEPRE / recaudado SIAF sin genéricas 8 y 9 · 3.7 = predial SISMEPRE / personal tributario RENAMU (1 a 500).")
    grafico(pg, "g3", b, "clusteredColumnChart", "Cat A-G[categoria]", ["D5 Indicador mediana"], ["Mediana"],
            colores_cat=COL)
    b = panel(pg, "tb", X2, y2, ANCHO_MEDIO, h, "Detalle de terciles")
    tabla(pg, "tb", b, ["Tercil[nivel]", "D5 n tercil", "D5 Mediana tercil", "D5 Índice mín tercil", "D5 Índice máx tercil"],
          ["Tercil", "n", "Cobranza mediana", "Índice mín", "Índice máx"], size=11)
    acciones(pg, 1197, [("Fortalecer donde capacidad y cobranza son bajas", "Tercil bajo con cobranza baja = prioridad de apoyo técnico."),
                        ("No usar el índice como predictor único", "La correlación es débil: la capacidad declarada no garantiza cobranza."),
                        ("Comparar dentro de la categoría", "Los terciles por categoría evitan comparar Lima con distritos rurales."),
                        ("Controlar valores extremos", "3.7 se limita a 1–500 trabajadores; 3.5 excluye cobranzas > 150 %.")],
             "SISMEPRE + RENAMU + SIAF; personal tributario RENAMU al 31-12-2021.")
    pg.guardar()
    return pg.pid


# ================================================================== D6
def d6():
    pg = Pagina(6, "6 · Calidad de datos", 1950)
    encabezado(pg, 6, "¿En qué cifras se puede confiar?",
               "Cobertura de categorías, cruce por ubigeo, consistencia SIAF–SISMEPRE, hallazgos de calidad y auditoría de ingesta",
               [("hallazgos[capa]", "Hallazgos de (capa)", None)])
    kpis(pg, 160, [("Con categoría A–G", "D6 % con categoría", "[D6 Txt categoría]"),
                   ("Cruce RENAMU ↔ SIAF por ubigeo", "D6 Txt cruce", "[D6 Txt SIAF sin RENAMU]"),
                   ("Hallazgos", "D6 Hallazgos", "[D6 Txt hallazgos]"),
                   ("Última ingesta", "D6 Última ingesta", "[D6 Txt última ingesta]")])
    y1, h = 347, 380
    w3 = (ANCHO - 60 - 40) / 3
    b = panel(pg, "g1", 30, y1, w3, h, "Municipalidades RENAMU por categoría")
    grafico(pg, "g1", b, "clusteredColumnChart", "dim_categoria[categoria]", ["D6 Municipalidades RENAMU"], ["Municipalidades"],
            colores_cat=COL, precision=0)
    b = panel(pg, "g1b", 30 + w3 + 20, y1, w3, h, "Origen de la categoría (municipalidades RENAMU)")
    grafico(pg, "g1b", b, "clusteredBarChart", "dim_municipalidad[fuente_categoria]", ["D6 Municipalidades RENAMU"],
            ["Municipalidades"], colores=[NAVY], precision=0)
    b = panel(pg, "dq", 30 + 2 * (w3 + 20), y1, w3, h, "Controles de calidad (último estado de cada control)")
    matriz(pg, "dq", b, "dq_checks[capa]", "dq_checks[estado]", ["D6 Controles"], ["Controles"], nombre_filas="Capa")
    y2 = y1 + h + 15
    b = panel(pg, "g2", 30, y2, ANCHO - 60, h, "Consistencia del predial: SIAF / SISMEPRE (mediana por año)",
              nota_medida="D6 Txt parciales")
    grafico(pg, "g2", b, "lineClusteredColumnComboChart", "consistencia_predial[anio]", ["D6 % a 10% (años completos)"],
            ["% a ±10 %"], colores=["#CBD5E0"], y2=["D6 Mediana SIAF/SISMEPRE (años completos)"],
            nombres_y2=["Mediana SIAF/SISMEPRE"], colores_y2=[NAVY], etiquetas=False)
    eje2 = pg.visuales[-1]["visual"]["objects"]["valueAxis"][0]["properties"]
    eje2.update({"secShow": lit(True), "secStart": lit(0), "secEnd": lit(2), "start": lit(0), "end": lit(1)})
    y3 = y2 + h + 15
    b = panel(pg, "tb1", 30, y3, ANCHO - 60, 230, "Hallazgos (controles en ALERTA o ERROR, último estado de cada control)")
    tabla(pg, "tb1", b, ["hallazgos[capa]", "hallazgos[objeto]", "hallazgos[control]", "hallazgos[estado]", "hallazgos[observado]",
                         "hallazgos[esperado]", "hallazgos[detalle]"],
          ["Capa", "Objeto", "Control", "Estado", "Observado", "Esperado", "Detalle"])
    y4 = y3 + 245
    b = panel(pg, "tb2", 30, y4, ANCHO_MEDIO, 420, "Cifras frente al documento del equipo",
              "“Referencia documento” = cifra calculada fuera del pipeline; no es reproducible. La verificación real está en tests/verificar_cifras.py.")
    tabla(pg, "tb2", b, ["controles_documento[descripcion]", "controles_documento[observado]",
                         "controles_documento[referencia_documento]", "controles_documento[estado]"],
          ["Control", "Observado (pipeline)", "Referencia documento", "Estado"], size=8)
    b = panel(pg, "tb3", X2, y4, ANCHO_MEDIO, 420, "Job de ingesta: archivos de la última corrida")
    tabla(pg, "tb3", b, ["ingesta_ultima[fuente]", "ingesta_ultima[archivo]", "ingesta_ultima[metodo]", "ingesta_ultima[estado]",
                         "ingesta_ultima[MB]", "ingesta_ultima[filas]", "ingesta_ultima[segundos]", "ingesta_ultima[sha256]"],
          ["Fuente", "Archivo", "Método", "Estado", "MB", "Filas", "Segundos", "SHA-256"], size=8)
    acciones(pg, y4 + 435, [("Revisar las municipalidades sin categoría", "No están en SISMEPRE ni se pudieron emparejar por nombre con el CSV del profesor."),
                            ("Declarar el n por categoría", "F y G casi no reportan predial: sus indicadores SISMEPRE no son comparables."),
                            ("Mantener el job de ingesta diario", "El año en curso se actualiza solo; la auditoría registra cada archivo y su huella."),
                            ("Usar SISMEPRE para el predial", "SIAF y SISMEPRE coinciden en la mayoría: la cifra del predial es confiable.")],
             "Auditoría del pipeline (data/audit: dq_checks, ingesta_ejecuciones, ingesta_carga) y capa gold.")
    pg.guardar()
    return pg.pid


# ================================================================== reporte
def escribir_reporte(nombres_medidas):
    MEDIDAS.clear()
    MEDIDAS.update(nombres_medidas)
    shutil.rmtree(REPORTE, ignore_errors=True)
    os.makedirs(PAGES)
    escribir_json(os.path.join(REPORTE, "definition.pbir"),
                  {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
                   "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NOMBRE}.SemanticModel"}}})
    escribir_json(os.path.join(REPORTE, "definition", "version.json"),
                  {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
                   "version": "2.0.0"})
    escribir_json(os.path.join(REPORTE, "definition", "report.json"), {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.3.0/schema.json",
        "themeCollection": {"baseTheme": {"name": TEMA, "reportVersionAtImport": {"visual": "2.12.0", "report": "3.4.0", "page": "2.3.1"},
                                          "type": "SharedResources"}},
        "objects": {"outspacePane": [{"properties": {"expanded": {"expr": {"Literal": {"Value": "false"}}}}}]},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources",
                              "items": [{"name": TEMA, "path": f"BaseThemes/{TEMA}.json", "type": "BaseTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized",
                     "defaultDrillFilterOtherVisuals": True, "allowChangeFilterTypes": True, "useEnhancedTooltips": True,
                     "useDefaultAggregateDisplayName": True}})
    tema = os.path.join(AQUI, "tema", f"{TEMA}.json")
    destino = os.path.join(REPORTE, "StaticResources", "SharedResources", "BaseThemes")
    os.makedirs(destino)
    shutil.copy(tema, destino)
    valores_por_defecto()
    ids = [d1(), d2(), d3(), d4(), d5(), d6()]
    escribir_json(os.path.join(PAGES, "pages.json"),
                  {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
                   "pageOrder": ids, "activePageName": ids[0]})
    with open(os.path.join(AQUI, f"{NOMBRE}.pbip"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
                   "version": "1.0", "artifacts": [{"report": {"path": f"{NOMBRE}.Report"}}],
                   "settings": {"enableAutoRecovery": True}}, f, indent=2)
    print("reporte listo:", os.path.join(AQUI, f"{NOMBRE}.pbip"))
