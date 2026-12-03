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
    def __init__(self, num, nombre, alto, vista="FitToWidth"):
        self.pid = hashlib.md5(f"recaudacion-pagina-{num}".encode()).hexdigest()[:20]
        self.nombre, self.alto, self.visuales, self.z, self.vista = nombre, alto, [], 1000, vista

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
                      {"$schema": SCHEMA_P, "name": self.pid, "displayName": self.nombre, "displayOption": self.vista,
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
    for i, item in enumerate(lista):
        etq, valor, detalle = item[:3]
        color = item[3] if len(item) > 3 else NAVY
        x = 30 + i * (w + gap)
        caja(pg, f"k{i}_caja", x, y, w, ALTO_KPI)
        texto(pg, f"k{i}_etq", x + 8, y + 4, w - 16, 34, etq.upper(), 8, MUTED, True)
        tarjeta(pg, f"k{i}_valor", x + 2, y + 28, w - 4, 80, valor, size=17, color=color)
        if detalle and detalle.startswith("["):
            tarjeta(pg, f"k{i}_det", x + 2, y + 96, w - 4, 76, detalle[1:-1], size=8, color=SLATE)
        elif detalle:
            texto(pg, f"k{i}_det", x + 8, y + 114, w - 16, 50, detalle, 8, SLATE)


ALTO_KPI = 172


def encabezado(pg, num, titulo, subtitulo, slicers):
    caja(pg, "hdr", 30, 20, ANCHO - 60, 126, CARD, LINE, 8)
    caja(pg, "hdr_barra", 30, 20, 9, 126, NAVY, None, 0)
    ancho_txt = ANCHO - 120 - len(slicers) * 270
    texto(pg, "hdr_meta", 50, 22, ancho_txt, 36, (f"Dashboard {num} de 6" if num <= 6 else "Anexo") + " · Recaudación municipal (SIAF + SISMEPRE + RENAMU) · datos: capa gold", 8, MUTED)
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
            etiquetas=True, leyenda=None, precision=None, y2=None, nombres_y2=None, colores_y2=None, color_etiquetas=SLATE,
            orden_medida=None, continuo=False):
    x, y, w, h = caja_xywh
    qs = {"Category": {"projections": [proj(categoria)]},
          "Y": {"projections": [proj(M(m), n) for m, n in zip(medidas, nombres)]}}
    if serie:
        qs["Series"] = {"projections": [proj(serie)]}
    if y2:
        qs["Y2"] = {"projections": [proj(M(m), n) for m, n in zip(y2, nombres_y2)]}
    orden = ({"field": campo_ref(M(orden_medida)), "direction": "Descending"} if orden_medida
             else {"field": campo_ref(categoria), "direction": "Ascending"})
    q = {"queryState": qs, "sortDefinition": {"sort": [orden]}}
    lab = {"show": lit(etiquetas), "fontSize": lit(8), "color": solid(color_etiquetas), "fontFamily": lit(FONT), "labelDisplayUnits": lit(1)}
    if precision is not None:
        lab["labelPrecision"] = lit(precision)
    ley = leyenda if leyenda is not None else (len(medidas) + len(y2 or []) > 1 or bool(serie))
    obj = {**ejes(categorico=not continuo, valor=not etiquetas or tipo in ("lineChart", "lineClusteredColumnComboChart")), "labels": props(lab),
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


# ================================================================== diseño del prototipo (Dashboards_Recaudacion_v3_9.pptx)
# Una pantalla 16:9 por dashboard: banner con el hallazgo, botones A–G, 5 tarjetas, 3 gráficos y 4 acciones.
AZUL, TEAL, NARANJA, ROJO_K, GRIS_B, BANNER, CLARO, PANEL_ACC = (
    "#2E6DB4", "#1E8C7E", "#DD8A2E", "#C94A4A", "#8A96A3", "#1F3A5F", "#CBD5E0", "#E8EEF6")
ALTO_PPT = 1080


def filtro_visual(campo, valores, excluir=False):
    """Filtro a nivel de visual (p. ej. ocultar 'TOTAL' en los botones de categoría)."""
    e, p = partes(campo)
    vals = [[{"Literal": {"Value": v if v in ("true", "false") else "'" + v + "'"}}] for v in valores]
    cond = {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": p}}], "Values": vals}}
    if excluir:
        cond = {"Not": {"Expression": cond}}
    return {"name": hashlib.md5(f"{campo}{valores}".encode()).hexdigest()[:20], "field": cref(e, p), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "t", "Entity": e, "Type": 0}], "Where": [{"Condition": cond}]}}


def con_filtros(pg, vid, filtros):
    for v in pg.visuales:
        if v["name"] == vid:
            v["filterConfig"] = {"filters": filtros}


def fila_texto(pg, clave, x, y, w, h, medida, size=10, color=SLATE, bold=False):
    """Texto o número dinámico alineado a la izquierda (tarjeta nueva de Power BI, sin etiqueta)."""
    d = {"id": "default"}
    obj = {"value": [{"properties": {"fontSize": lit(size), "fontColor": solid(color), "fontFamily": lit(FONT), "bold": lit(bold),
                                     "horizontalAlignment": lit("left"), "textWrap": lit(True), "labelDisplayUnits": lit(1)},
                      "selector": d}],
           "label": [{"properties": {"show": lit(False)}, "selector": d}],
           "layout": [{"properties": {"alignment": lit("left"), "paddingUniform": lit(0), "backgroundShow": lit(False)}, "selector": d}],
           "accentBar": [{"properties": {"show": lit(False)}, "selector": d}],
           "fillCustom": [{"properties": {"show": lit(False), "transparency": lit(100)}, "selector": d}],
           "outline": [{"properties": {"show": lit(False)}, "selector": d}],
           "padding": [{"properties": {"paddingUniform": lit(0)}, "selector": d}]}
    return pg.add(clave, "cardVisual", x, y, w, h, query={"queryState": {"Data": {"projections": [proj(M(medida))]}}},
                  objects=obj)


def texto_o_medida(pg, clave, x, y, w, h, valor, size, color, bold=False):
    if valor.startswith("["):
        return fila_texto(pg, clave, x, y, w, h, valor[1:-1], size, color, bold)
    return texto(pg, clave, x, y, w, h, valor, size, color, bold)


def banner(pg, num, titulo, subtitulo, meta, botones, nota, anio=None):
    """botones = (campo, valores a ocultar); anio = (campo, nombre, defecto) para el desplegable de año."""
    caja(pg, "ban", 30, 18, ANCHO - 60, 152, BANNER, None, 10)
    texto(pg, "ban_tit", 56, 24, 1020, 64, titulo, 22, "#FFFFFF", True)
    texto_o_medida(pg, "ban_sub", 60, 86, 1010, 44, subtitulo, 11, "#FFFFFF")
    texto_o_medida(pg, "ban_meta", 60, 130, 1010, 32, meta, 9, CLARO)
    texto(pg, "ban_seg", 1330, 24, 545, 30, "Segmentación: categoría de municipalidad", 9, CLARO)
    campo, ocultar = botones
    obj = {"data": props({"mode": lit("Basic")}),
           "general": props({"orientation": lit(1)}),
           "selection": props({"singleSelect": lit(True), "strictSingleSelect": lit(False), "selectAllCheckboxEnabled": lit(False)}),
           "items": props({"textSize": lit(11), "fontFamily": lit(FONT), "fontColor": solid(BANNER), "background": solid("#FFFFFF"),
                           "outline": lit("Frame"), "outlineColor": solid("#FFFFFF"), "bold": lit(True), "padding": lit(2)}),
           "header": props({"show": lit(False)})}
    q = {"queryState": {"Values": {"projections": [dict(proj(campo, "Categoría"), active=True)]}},
         "sortDefinition": {"sort": [{"field": campo_ref(campo), "direction": "Ascending"}]}}
    vid = pg.add("botones", "slicer", 1330, 52, 545, 62, query=q, objects=obj)
    if ocultar:
        con_filtros(pg, vid, [filtro_visual(campo, ocultar, excluir=True)])
    texto_o_medida(pg, "ban_nota", 1330, 120, 545, 40, nota, 9, CLARO)
    if anio:
        campo_a, nombre, defecto = anio
        segmentador(pg, "f_anio", 1090, 40, 220, 96, campo_a, nombre, defecto)
        v = pg.visuales[-1]["visual"]["objects"]
        v["header"][0]["properties"]["fontColor"] = solid("#FFFFFF")


def kpis_ppt(pg, lista, y=186):
    """lista = [(etiqueta o [medida], medida valor, detalle o [medida], color)]"""
    n, gap = len(lista), 16
    w = (ANCHO - 60 - gap * (n - 1)) / n
    for i, (etq, valor, detalle, color) in enumerate(lista):
        x = 30 + i * (w + gap)
        caja(pg, f"k{i}_caja", x, y, w, 150, CARD, "#D5DCE6", 4)
        texto_o_medida(pg, f"k{i}_etq", x + 14, y + 6, w - 24, 36, etq, 11, "#2D3748")
        fila_texto(pg, f"k{i}_valor", x + 14, y + 40, w - 24, 62, valor, 22 if valor != "D3 Dispersión" else 18, color, True)
        texto_o_medida(pg, f"k{i}_det", x + 14, y + 104, w - 24, 42, detalle, 9, MUTED)


def panel_ppt(pg, clave, i, titulo, nota):
    """Panel i (0, 1, 2) de la fila de gráficos; devuelve el área del gráfico."""
    w = (ANCHO - 60 - 2 * 18) / 3
    x, y, h = 30 + i * (w + 18), 352, 512
    caja(pg, clave + "_panel", x, y, w, h, CARD, "#D5DCE6", 4)
    texto(pg, clave + "_tit", x + 14, y + 8, w - 28, 40, titulo, 12, BANNER, True)
    texto_o_medida(pg, clave + "_nota", x + 14, y + h - 46, w - 28, 42, nota, 9, MUTED)
    return x + 8, y + 50, w - 16, h - 100


def color_resaltado(pg, medida_color):
    """Colorea cada barra con una medida (resalta la categoría elegida en los botones)."""
    obj = pg.visuales[-1]["visual"]["objects"]
    obj["dataPoint"] = [{"properties": {"fill": {"solid": {"color": {"expr": mref("_Medidas", medida_color)}}}},
                         "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}}]


FIJO = {AZUL: "Color fijo azul", TEAL: "Color fijo teal", NARANJA: "Color fijo naranja"}


def barras(pg, clave, area, categoria, medida, nombre, color_medida=None, color=None, tipo="clusteredColumnChart", **kw):
    vid = grafico(pg, clave, area, tipo, categoria, [medida], [nombre], leyenda=False, **kw)
    color_medida = color_medida or FIJO[color]
    lab = pg.visuales[-1]["visual"]["objects"]["labels"][0]["properties"]
    lab["fontSize"] = lit(10)
    lab["labelPosition"] = lit("OutsideEnd")
    if color_medida:
        color_resaltado(pg, color_medida)
    return vid


def acciones_ppt(pg, items, fuente):
    y = 878
    caja(pg, "acc", 30, y, ANCHO - 60, 160, PANEL_ACC, "#D5DCE6", 6)
    texto(pg, "acc_tit", 50, y + 6, 900, 32, "Acciones y decisiones que habilita este dashboard", 11, BANNER, True)
    gap = 16
    w = (ANCHO - 100 - gap * 3) / 4
    for i, (a, b) in enumerate(items):
        x = 50 + i * (w + gap)
        caja(pg, f"acc_{i}_caja", x, y + 40, w, 110, CARD, "#D5DCE6", 2)
        pg.add(f"acc_{i}_num", "shape", x + 12, y + 58, 36, 36,
               objects={"shape": props({"tileShape": lit("oval")}),
                        "fill": [{"properties": {"fillColor": solid(NARANJA), "transparency": lit(0)}, "selector": {"id": "default"}}],
                        "outline": props({"show": lit(False)})})
        pg.add(f"acc_{i}_n", "textbox", x + 12, y + 58, 36, 36, objects={"general": props({"paragraphs": [
            {"textRuns": [{"value": str(i + 1), "textStyle": {"fontFamily": FONT, "fontSize": "10pt", "color": "#FFFFFF", "fontWeight": "bold"}}],
             "horizontalTextAlignment": "center"}]})})
        texto(pg, f"acc_{i}_a", x + 58, y + 44, w - 66, 46, a, 9, "#1A202C", True)
        texto(pg, f"acc_{i}_b", x + 58, y + 90, w - 66, 58, b, 8, MUTED)
    texto(pg, "pie", 30, y + 164, ANCHO - 60, 34, "Fuente: " + fuente, 8, MUTED)


CATS_AE = ["F", "G"]   # para ocultar F y G en los gráficos solo A–E


# ================================================================== D1
def d1():
    pg = Pagina(1, "1 · Presupuesto vs recaudación", ALTO_PPT, "FitToPage")
    banner(pg, 1, "¿Se recauda lo que se presupuesta?", "[D1 Subtítulo]", "[D1 Meta]",
           ("Sel Categoría D1[categoria]", ["SIN"]), "[D1 Nota filtro]", anio=("Sel Año D1[opcion]", "Año", "Último año completo"))
    kpis_ppt(pg, [("[D1 Lbl ejecución]", "D1 Ejecución", "[D1 Txt ejecución 2022]", AZUL),
                  ("[D1 Lbl recaudado]", "D1 Recaudado txt", "[D1 Txt recaudado inicio]", AZUL),
                  ("[D1 Lbl PIM]", "D1 PIM txt", "[D1 Txt PIM 2022]", AZUL),
                  ("[D1 Lbl PIA]", "D1 PIA txt", "[D1 Txt PIA 2022]", AZUL),
                  ("[D1 Lbl diferencia]", "D1 Diferencia txt", "[D1 Txt diferencia]", NARANJA)])
    completos = [filtro_visual("dim_anio[es_parcial]", ["false"])]
    a = panel_ppt(pg, "g1", 0, "Ejecución nacional (recaudado / PIM, %)", "[D1 Txt quiebre]")
    vid = grafico(pg, "g1", a, "lineChart", "dim_anio[anio]", ["D1 Ejecución serie"], ["Ejecución"], colores=[AZUL], leyenda=False,
                  continuo=True)
    pg.visuales[-1]["visual"]["objects"]["labels"][0]["properties"].update({"fontSize": lit(9), "labelPosition": lit("Above")})
    con_filtros(pg, vid, completos)
    a = panel_ppt(pg, "g2", 1, "PIA, PIM y recaudado (miles de millones S/)",
                  "PIA = presupuesto inicial; PIM = modificado. Años completos.")
    vid = grafico(pg, "g2", a, "clusteredColumnChart", "dim_anio[anio]",
                  ["D1 PIA mil M serie", "D1 PIM mil M serie", "D1 Recaudado mil M serie"], ["PIA", "PIM", "Recaudado"],
                  colores=[GRIS_B, AZUL, NARANJA], etiquetas=False, continuo=True)
    con_filtros(pg, vid, completos)
    a = panel_ppt(pg, "g3", 2, "Razón PIM / PIA (veces)", "[D1 Txt PIM/PIA]")
    vid = barras(pg, "g3", a, "dim_anio[anio]", "D1 PIM/PIA serie", "PIM / PIA", color=TEAL, continuo=True)
    con_filtros(pg, vid, completos)
    acciones_ppt(pg, [("Marcar el quiebre de 2023", "No comparar años como equivalentes."),
                      ("Comparar dentro de la categoría A–G", "Evita priorizar solo por tamaño."),
                      ("Calcular PIM / PIA solo si PIA > 0", "Hay rubros con PIM sin PIA."),
                      ("Aplicar semáforo con meta 100 % del PIM", "La causa del cambio de 2023 no se explica con estos datos.")],
                 "SIAF (MEF), municipalidades (NIVEL_GOBIERNO = M, sin mancomunidades), soles corrientes. Medidas base: PIA, PIM y recaudado.")
    pg.guardar()
    return pg.pid


# ================================================================== D2
def d2():
    pg = Pagina(2, "2 · Estructura de ingreso y gasto", ALTO_PPT, "FitToPage")
    banner(pg, 2, "¿Cómo se forma el ingreso y en qué se gasta?", "[D2 Subtítulo]", "[D2 Meta]",
           ("Sel Categoría[categoria]", ["TOTAL"]), "Medianas por categoría (n por categoría en gold)")
    kpis_ppt(pg, [("Autonomía financiera", "D2 3.2 agregado", "[D2 Txt kpi 3.2]", AZUL),
                  ("Dependencia de transferencias", "D2 3.2b agregado", "[D2 Txt kpi 3.2b]", NARANJA),
                  ("Inversión en el gasto", "D2 3.3 agregado", "[D2 Txt kpi 3.3]", AZUL),
                  ("Personal en el gasto", "D2 3.3b agregado", "[D2 Txt kpi 3.3b]", AZUL),
                  ("Cobertura del gasto corriente", "D2 3.4 agregado", "[D2 Txt kpi 3.4]", NARANJA)])
    a = panel_ppt(pg, "g1", 0, "3.2 Autonomía financiera (mediana, %)", "C = A + 0,5 (P − A) por categoría.")
    barras(pg, "g1", a, "Cat A-G[categoria]", "D2 3.2 A", "Mediana", "Color azul")
    a = panel_ppt(pg, "g2", 1, "3.3 Gasto de capital / gasto total (mediana, %)", "[D2 Txt 3.3 nota]")
    barras(pg, "g2", a, "Cat A-G[categoria]", "D2 3.3 A", "Mediana", "Color teal")
    a = panel_ppt(pg, "g3", 2, "3.4 Cobertura del gasto corriente (mediana, %)", "[D2 Txt 3.4 nota]")
    barras(pg, "g3", a, "Cat A-G[categoria]", "D2 3.4 A", "Mediana", "Color naranja")
    acciones_ppt(pg, [("Apoyar categorías con baja autonomía", "E, F y G tienen la menor autonomía por mediana."),
                      ("Priorizar inversión donde pesa poco", "Ver la categoría con menor gasto de capital (3.3)."),
                      ("Alertar cobertura bajo la meta", "Cada municipalidad frente a su categoría."),
                      ("Comparar solo dentro de la categoría", "El semáforo es relativo a cada categoría.")],
                 "RENAMU 2022 (INEI), módulo de finanzas: ingresos C96 y gastos C97 del ejercicio 2021; municipalidades con categoría A–G. Soles corrientes.")
    pg.guardar()
    return pg.pid


# ================================================================== D3
def d3():
    pg = Pagina(3, "3 · Cobranza predial", ALTO_PPT, "FitToPage")
    banner(pg, 3, "¿Cuánto del predial emitido se cobra?", "[D3 Subtítulo]", "[D3 Meta]",
           ("Sel Categoría[categoria]", ["TOTAL"]), "[D3 Nota filtro]", anio=("Sel Año D3[opcion]", "Año", "2021"))
    kpis_ppt(pg, [("[D3 Lbl cobranza]", "D3 A", "[D3 Txt cobranza]", AZUL),
                  ("[D3 Lbl meta]", "D3 Meta C kpi", "[D3 Txt potencial]", TEAL),
                  ("Dispersión p10 – p90", "D3 Dispersión", "Entre municipalidades", NARANJA),
                  ("[D3 Lbl latencia]", "D3 Latencia kpi", "[D3 Txt latencia]", NARANJA),
                  ("Sin dato en F y G", "D3 Sin dato txt", "[D3 Txt sin predial]", ROJO_K)])
    a = panel_ppt(pg, "g1", 0, "Cobranza corriente por categoría (%)", "A = mediana · P = cuartil superior · C = A + 0,5 (P − A).")
    grafico(pg, "g1", a, "clusteredColumnChart", "Cat A-G[categoria]", ["D3 A", "D3 C", "D3 P"], ["Actual (A)", "Meta (C)", "Potencial (P)"],
            colores=[AZUL, TEAL, GRIS_B], precision=0)
    a = panel_ppt(pg, "g2", 1, "Semáforo (% de municipalidades)", "Relativo a la meta de su categoría; no compara categorías.")
    grafico(pg, "g2", a, "columnChart", "Cat A-G[categoria]", ["D3 pct_verde", "D3 pct_ambar", "D3 pct_rojo"], ["Verde", "Ámbar", "Rojo"],
            colores=["#3DA35D", "#E3B341", "#C94A4A"], precision=0, color_etiquetas="#FFFFFF")
    a = panel_ppt(pg, "g3", 2, "Incidencia de latencia (C − A) / C (%)", "Cuánto falta para llegar a la meta.")
    barras(pg, "g3", a, "Cat A-G[categoria]", "D3 latencia", "Latencia", "Color naranja")
    acciones_ppt(pg, [("Priorizar la de mayor latencia", "Es la más lejos de su meta (tarjeta “Mayor latencia”)."),
                      ("Reportar mediana y cuartiles", "El agregado depende de pocas municipalidades grandes."),
                      ("Revisar las municipalidades en rojo", "Están lejos de la meta de su propia categoría."),
                      ("Ampliar el reporte a F y G", "Hoy casi no reportan emisión predial.")],
                 "SISMEPRE (MEF), estadística predial (formularios 3A y 3B): cobranza corriente = recaudación ordinaria / emisión afecta; válidas ≤ 150 %. Soles corrientes.")
    pg.guardar()
    return pg.pid


# ================================================================== D4
def d4():
    pg = Pagina(4, "4 · Capacidad tributaria", ALTO_PPT, "FitToPage")
    banner(pg, 4, "¿Qué capacidad de gestión tributaria hay?", "[D4 Subtítulo]", "[D4 Meta]",
           ("Sel Categoría[categoria]", ["TOTAL"]), "[D4 Nota filtro]")
    kpis_ppt(pg, [("Usan el SRTM", "D4 % usa_srtm", "[D4 Txt n RENAMU]", AZUL),
                  ("Sistema de renta", "D4 % tiene_sist_renta", "Sistema de administración tributaria", AZUL),
                  ("Personal exclusivo", "D4 % personal_exclusivo", "Personal dedicado solo a tributos", AZUL),
                  ("Área de ejecución coactiva", "D4 % area_coactiva", "Cuentan con área de cobranza forzosa", NARANJA),
                  ("Pago en línea", "D4 % pago_linea", "Pago de tributos por página web", ROJO_K)])
    a = panel_ppt(pg, "g1", 0, "Subíndice RENAMU, 5 prácticas (mediana, %)", "Comparable en las siete categorías.")
    barras(pg, "g1", a, "Cat A-G[categoria]", "D4 3.9a A", "Mediana", "Color azul")
    a = panel_ppt(pg, "g2", 1, "Prácticas del cuestionario SISMEPRE (% Sí)", "[D4 Txt SISMEPRE nota]")
    vid = barras(pg, "g2", a, "Prácticas filas[corta]", "D4 Práctica % Sí", "% Sí", color=TEAL, tipo="clusteredBarChart",
                 orden_medida="D4 Práctica % Sí")
    con_filtros(pg, vid, [filtro_visual("Prácticas filas[fuente]", ["SISMEPRE"])])
    a = panel_ppt(pg, "g3", 2, "Prácticas RENAMU por categoría (% que la tiene)", "Brecha marcada entre D y E.")
    grafico(pg, "g3", a, "clusteredColumnChart", "Cat A-G[categoria]", ["D4 % tiene_sist_renta", "D4 % personal_exclusivo", "D4 % area_coactiva"],
            ["Sistema de renta", "Personal exclusivo", "Área coactiva"], colores=[AZUL, TEAL, NARANJA], precision=0)
    acciones_ppt(pg, [("Apoyo técnico en E, F y G", "Tienen el menor subíndice RENAMU."),
                      ("Impulsar SRTM y pago en línea", "Son las prácticas RENAMU menos extendidas."),
                      ("Reforzar la fiscalización", "Es de las prácticas del cuestionario con menor % de Sí."),
                      ("Comparar A–G con el subíndice RENAMU", "El índice combinado solo es comparable en A–E.")],
                 "RENAMU 2022 (municipalidades con categoría) y cuestionario de gestión tributaria de SISMEPRE (aplicación 2022).")
    pg.guardar()
    return pg.pid


# ================================================================== D5
def d5():
    pg = Pagina(5, "5 · Capacidad vs cobranza", ALTO_PPT, "FitToPage")
    banner(pg, 5, "¿La capacidad se asocia con la cobranza?", "[D5 Subtítulo]", "[D5 Meta]",
           ("Sel Grupo D5[grupo]", ["A-E"]), "[D5 Nota filtro]", anio=("Sel Año D5[anio]", "Año", DEF["anio_d5"]))
    kpis_ppt(pg, [("Correlación índice–cobranza (A–E)", "D5 rho A-E", "[D5 Txt rho kpi]", NARANJA),
                  ("Cobranza con índice bajo", "D5 Mediana bajo", "[D5 Txt mediana bajo]", AZUL),
                  ("Cobranza con índice alto", "D5 Mediana alto", "[D5 Txt mediana alto]", AZUL),
                  ("Peso del predial en lo recaudado", "D5 3.6 A", "[D5 Txt 3.6 kpi]", AZUL),
                  ("Predial por trabajador", "D5 3.7 txt", "[D5 Txt 3.7 kpi]", AZUL)])
    a = panel_ppt(pg, "g1", 0, "3.8 Cobranza por nivel del índice (mediana, %)", "[D5 Txt terciles]")
    barras(pg, "g1", a, "Tercil[nivel]", "D5 Mediana tercil", "Cobranza mediana", color=AZUL)
    solo_ae = [filtro_visual("Cat A-G[categoria]", CATS_AE, excluir=True)]
    a = panel_ppt(pg, "g2", 1, "3.6 Peso del predial en lo recaudado (mediana, %)", "[D5 Txt 3.6 nota]")
    vid = barras(pg, "g2", a, "Cat A-G[categoria]", "D5 3.6 A", "Mediana", "Color teal")
    con_filtros(pg, vid, solo_ae)
    a = panel_ppt(pg, "g3", 2, "3.7 Predial por trabajador (miles de S/, mediana)",
                  "Personal tributario RENAMU (1 a 500 trabajadores).")
    vid = barras(pg, "g3", a, "Cat A-G[categoria]", "D5 3.7 miles", "Miles de S/", "Color naranja")
    con_filtros(pg, vid, solo_ae)
    acciones_ppt(pg, [("Fortalecer capacidad donde ambas son bajas", "Tercil bajo con cobranza baja = prioridad de apoyo técnico."),
                      ("No usar el índice como predictor único", "La correlación de rangos es débil."),
                      ("Fijar un tope de soles por trabajador", "Hay valores extremos que distorsionan el agregado."),
                      ("Comparar dentro de la categoría", "El tamaño explica parte de la diferencia.")],
                 "SISMEPRE, SIAF y RENAMU 2021–2022. Terciles del índice calculados en A–E. Soles corrientes.")
    pg.guardar()
    return pg.pid


# ================================================================== D6
def d6():
    pg = Pagina(6, "6 · Calidad de datos", ALTO_PPT, "FitToPage")
    banner(pg, 6, "¿En qué cifras se puede confiar?", "[D6 Contexto]",
           "Dashboard 6 · Analítico · control de calidad de datos · SIAF, SISMEPRE, RENAMU y categorías",
           ("Sel Categoría[categoria]", ["TOTAL"]), "Control por fuente y por categoría")
    kpis_ppt(pg, [("Con categoría A–G", "D6 % con categoría", "[D6 Txt categoría]", AZUL),
                  ("Rutas de categoría que coinciden", "D6 Rutas coinciden", "[D6 Txt rutas]", "#3DA35D"),
                  ("SISMEPRE vs SIAF (±5 %) · 2021", "D6 Txt cruce valor", "[D6 Txt cruce detalle]", AZUL),
                  ("SISMEPRE: filas en cero", "D6 SISMEPRE filas en cero", "Formularios sin montos; se excluyen", NARANJA),
                  ("RENAMU: celdas en blanco", "D6 RENAMU celdas en blanco", "Blancos o espacios: pasan a nulo", NARANJA)])
    a = panel_ppt(pg, "g1", 0, "Controles de calidad por fuente (último estado)", "[D6 Txt controles]")
    grafico(pg, "g1", a, "barChart", "dq_checks[fuente]", ["D6 Controles"], ["Controles"], serie="dq_checks[estado]",
            colores_cat={"OK": "#3DA35D", "INFO": "#A0AEC0", "ALERTA": NARANJA, "ERROR": ROJO_K}, precision=0,
            orden_medida="D6 Controles", etiquetas=False)
    pg.visuales[-1]["visual"]["objects"]["totals"] = props({"show": lit(True), "fontSize": lit(10)})
    a = panel_ppt(pg, "g2", 1, "Fuente de la categoría de cada municipalidad", "Dos rutas: CLASIFICACION de SISMEPRE y catálogo CSV por nombre.")
    barras(pg, "g2", a, "dim_municipalidad[origen_categoria]", "D6 Municipalidades por origen", "Municipalidades", color=TEAL,
           tipo="clusteredBarChart", orden_medida="D6 Municipalidades por origen")
    a = panel_ppt(pg, "g3", 2, "Municipalidades por categoría (RENAMU)", "[D6 Txt C]")
    barras(pg, "g3", a, "dim_categoria[categoria]", "D6 Municipalidades RENAMU", "Municipalidades", "Color naranja")
    acciones_ppt(pg, [("Corregir llaves sin categoría", "Homónimos sin llave geográfica: no se emparejan por nombre."),
                      ("Declarar el n por categoría", "F y G casi no reportan predial; C es la más pequeña."),
                      ("Mantener el job de ingesta diario", "Cada archivo queda auditado (filas, huella SHA-256). Detalle en la página 7."),
                      ("Usar SISMEPRE para el predial", "La mayoría coincide con el SIAF a ±5 %.")],
                 "auditoría del pipeline (data/audit: dq_checks, ingesta) y capa gold; SIAF, SISMEPRE, RENAMU 2022 y CSV de categorías.")
    pg.guardar()
    return pg.pid


# ================================================================== anexo (detalle de auditoría que no entra en la pantalla del D6)
def d7():
    pg = Pagina(7, "7 · Anexo: auditoría", 1500)
    encabezado(pg, 7, "Anexo del dashboard 6: detalle de auditoría",
               "Consistencia SIAF–SISMEPRE por año, hallazgos, cifras frente al documento y archivos del job de ingesta", [])
    b = panel(pg, "g4", 30, 160, ANCHO - 60, 360, "Consistencia del predial SIAF / SISMEPRE por año (todas las categorías)",
              nota_medida="D6 Txt parciales")
    grafico(pg, "g4", b, "lineClusteredColumnComboChart", "consistencia_predial[anio]", ["D6 % a 5% (años completos)"],
            ["% a ±5 %"], colores=[AZUL], y2=["D6 Mediana SIAF/SISMEPRE (años completos)"],
            nombres_y2=["Mediana SIAF/SISMEPRE"], colores_y2=[NAVY], etiquetas=False)
    pg.visuales[-1]["visual"]["objects"]["valueAxis"][0]["properties"].update(
        {"secShow": lit(True), "secStart": lit(0), "secEnd": lit(2), "start": lit(0), "end": lit(1)})
    b = panel(pg, "tb1", 30, 535, ANCHO - 60, 200, "Hallazgos (controles en ALERTA o ERROR, último estado de cada control)")
    tabla(pg, "tb1", b, ["hallazgos[capa]", "hallazgos[objeto]", "hallazgos[control]", "hallazgos[estado]", "hallazgos[observado]",
                         "hallazgos[esperado]", "hallazgos[detalle]"],
          ["Capa", "Objeto", "Control", "Estado", "Observado", "Esperado", "Detalle"])
    b = panel(pg, "tb2", 30, 750, ANCHO_MEDIO, 520, "Cifras frente al documento del equipo",
              "“Referencia documento” = cifra calculada fuera del pipeline; no es reproducible. La verificación real está en tests/verificar_cifras.py.")
    tabla(pg, "tb2", b, ["controles_documento[descripcion]", "controles_documento[observado]",
                         "controles_documento[referencia_documento]", "controles_documento[estado]"],
          ["Control", "Observado (pipeline)", "Referencia documento", "Estado"], size=8)
    b = panel(pg, "tb3", X2, 750, ANCHO_MEDIO, 520, "Job de ingesta: archivos de la última corrida", nota_medida="D6 Txt última ingesta")
    tabla(pg, "tb3", b, ["ingesta_ultima[fuente]", "ingesta_ultima[archivo]", "ingesta_ultima[metodo]", "ingesta_ultima[estado]",
                         "ingesta_ultima[MB]", "ingesta_ultima[filas]", "ingesta_ultima[segundos]", "ingesta_ultima[sha256]"],
          ["Fuente", "Archivo", "Método", "Estado", "MB", "Filas", "Segundos", "SHA-256"], size=8)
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
    ids = [d1(), d2(), d3(), d4(), d5(), d6(), d7()]
    escribir_json(os.path.join(PAGES, "pages.json"),
                  {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
                   "pageOrder": ids, "activePageName": ids[0]})
    with open(os.path.join(AQUI, f"{NOMBRE}.pbip"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
                   "version": "1.0", "artifacts": [{"report": {"path": f"{NOMBRE}.Report"}}],
                   "settings": {"enableAutoRecovery": True}}, f, indent=2)
    print("reporte listo:", os.path.join(AQUI, f"{NOMBRE}.pbip"))
