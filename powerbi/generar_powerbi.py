"""Genera el proyecto Power BI (PBIP) de los 6 dashboards, conectado a la capa gold.

    python powerbi/generar_powerbi.py          (con Power BI Desktop cerrado)

Escribe:
  powerbi/Recaudacion_Municipal.pbip
  powerbi/Recaudacion_Municipal.SemanticModel/   modelo TMDL: tablas gold y auditoría (Parquet), medidas DAX
  powerbi/Recaudacion_Municipal.Report/          6 páginas PBIR, con los mismos indicadores y filtros que los HTML

Reglas (las mismas de los dashboards HTML):
  * Ningún número escrito a mano: todo sale de data/gold y data/audit (Parquet) por medio de medidas DAX.
  * La ruta del proyecto es un parámetro (RutaProyecto). abrir_powerbi.ps1 lo ajusta a la carpeta de cada PC.
  * Los filtros son tablas desconectadas: elegir año, categoría, indicador, etc. cambia las tarjetas y los gráficos
    igual que en el HTML; sin selección se usa el mismo valor por defecto que el HTML (último año completo, todas
    las categorías, 3.2, A–E, 3.6...).
  * tests/verificar_powerbi.ps1 consulta el modelo abierto en Power BI Desktop y compara con los JSON de los HTML.

El generador solo se vuelve a correr si cambian las tablas gold o el diseño; el resultado queda en el repositorio.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import shutil
import uuid

import pyarrow.parquet as pq

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
NOMBRE = "Recaudacion_Municipal"
MODELO = os.path.join(AQUI, f"{NOMBRE}.SemanticModel")
REPORTE = os.path.join(AQUI, f"{NOMBRE}.Report")
TEMA = "Fluent2-CY26SU08"


def guid(*partes) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "recaudacion-municipal/" + "/".join(partes)))


def q(nombre: str) -> str:
    """Nombre TMDL: entre comillas simples si tiene caracteres especiales."""
    if nombre.replace("_", "").isalnum() and nombre.isascii() and not nombre[0].isdigit():
        return nombre
    return "'" + nombre.replace("'", "''") + "'"


# =============================================================================== MODELO
# --- tablas Parquet (gold y auditoría) ---------------------------------------------
GOLD = ["dim_anio", "dim_categoria", "dim_indicador", "dim_municipalidad", "fact_siaf_muni_anio",
        "fact_indicador_muni", "fact_indicador_resumen", "fact_cobranza_capacidad_muni", "mart_composicion",
        "mart_practicas_capacidad", "mart_cobranza_capacidad", "mart_correlacion_capacidad", "controles_documento"]
AUDIT = ["dq_checks", "ingesta_ejecuciones", "ingesta_carga"]
TIPO_TMDL = {"string": "string", "int32": "int64", "int64": "int64", "double": "double", "bool": "boolean"}
TIPO_M = {"string": "type text", "int64": "Int64.Type", "double": "type number", "boolean": "type logical",
          "dateTime": "type datetime"}


def esquema(carpeta: str):
    archivo = sorted(glob.glob(os.path.join(carpeta, "**", "*.parquet"), recursive=True))[-1]
    cols = []
    for f in pq.read_schema(archivo):
        if f.name in ("_run_id", "_proc_ts"):
            continue
        t = str(f.type)
        cols.append((f.name, "dateTime" if t.startswith("timestamp") else TIPO_TMDL[t]))
    return cols


def m_parquet(subruta: str, cols, con_run_id: bool) -> str:
    lista = ", ".join(f'"{c}"' for c, _ in cols)
    tipos = ", ".join(f'{{"{c}", {TIPO_M[t]}}}' for c, t in cols)
    run = ('    ConCorrida = Table.AddColumn(Parquet, "run_id", each Text.BetweenDelimiters([Folder Path], "run_id=", "\\"), type text),\n'
           if con_run_id else '    ConCorrida = Parquet,\n')
    sel = '{"run_id", "Datos"}' if con_run_id else '{"Datos"}'
    tipos = (tipos + ', {"run_id", type text}') if con_run_id else tipos
    return (f'let\n'
            f'    Archivos = Folder.Files(RutaProyecto & "\\data\\{subruta}"),\n'
            f'    Parquet = Table.SelectRows(Archivos, each Text.Lower([Extension]) = ".parquet" and not Text.StartsWith([Name], ".")),\n'
            f'{run}'
            f'    ConDatos = Table.AddColumn(ConCorrida, "Datos", each Parquet.Document([Content])),\n'
            f'    Expandida = Table.ExpandTableColumn(Table.SelectColumns(ConDatos, {sel}), "Datos", {{{lista}}}),\n'
            f'    Tipos = Table.TransformColumnTypes(Expandida, {{{tipos}}})\n'
            f'in\n'
            f'    Tipos')


# --- columnas calculadas -----------------------------------------------------------
COL_CALC = {
    "dq_checks": [("es_ultimo", "boolean",
                   "dq_checks[ts] = CALCULATE(MAX(dq_checks[ts]), ALLEXCEPT(dq_checks, dq_checks[capa], dq_checks[objeto], dq_checks[control]))"),
                  # misma regla que dash_datos.fuente_control
                  ("fuente", "string",
                   'SWITCH(TRUE(), CONTAINSSTRING(dq_checks[objeto], "dim_municipalidad"), IF(CONTAINSSTRING(dq_checks[control], "categoria"), "Categorías", "Cruce entre fuentes"), '
                   'dq_checks[capa] = "gold", "Indicadores (gold)", '
                   'CONTAINSSTRING(dq_checks[objeto], "categorias") || CONTAINSSTRING(dq_checks[objeto], "sismepre_categoria"), "Categorías", '
                   'CONTAINSSTRING(dq_checks[objeto], "siaf"), "SIAF", CONTAINSSTRING(dq_checks[objeto], "sismepre"), "SISMEPRE", '
                   'CONTAINSSTRING(dq_checks[objeto], "renamu"), "RENAMU", "Otros")')],
    "dim_municipalidad": [("origen_categoria", "string",
                           'SWITCH(dim_municipalidad[fuente_categoria], "SISMEPRE", "SISMEPRE (CLASIFICACION)", '
                           '"CSV_PROFESOR", "CSV del profesor (por nombre)", "SISMEPRE_2019_2023", "SISMEPRE 2019–2023", '
                           '"SIN", "Sin categoría", dim_municipalidad[fuente_categoria])')],
}

# --- tablas calculadas (filtros desconectados y tablas derivadas) -------------------
CATS = '{"A", "B", "C", "D", "E", "F", "G"}'
TABLAS_CALC = {
    "_Medidas": ('ROW("_", "")', [("_", "string", True)]),
    "Sel Año D1": ('UNION(ROW("anio", BLANK(), "es_parcial", FALSE(), "opcion", "Último año completo", "orden", 0),\n'
                   '    SELECTCOLUMNS(dim_anio, "anio", dim_anio[anio], "es_parcial", dim_anio[es_parcial], '
                   '"opcion", FORMAT(dim_anio[anio], "0") & IF(dim_anio[es_parcial], " (en curso, parcial)", ""), "orden", 10000 - dim_anio[anio]))',
                   [("anio", "int64", True), ("es_parcial", "boolean", True), ("opcion", "string", False), ("orden", "int64", True)]),
    "Sel Categoría D1": ('SELECTCOLUMNS(dim_categoria, "categoria", dim_categoria[categoria], "orden", dim_categoria[orden])',
                         [("categoria", "string", False), ("orden", "int64", True)]),
    "Cat A-G": (f'SELECTCOLUMNS(FILTER(dim_categoria, dim_categoria[categoria] IN {CATS}), "categoria", dim_categoria[categoria], "orden", dim_categoria[orden])',
                [("categoria", "string", False), ("orden", "int64", True)]),
    "Sel Categoría": (f'UNION(ROW("categoria", "TOTAL", "etiqueta", "Todas (A–G)", "orden", 0), '
                      f'SELECTCOLUMNS(FILTER(dim_categoria, dim_categoria[categoria] IN {CATS}), "categoria", dim_categoria[categoria], '
                      f'"etiqueta", "Categoría " & dim_categoria[categoria], "orden", dim_categoria[orden]))',
                      [("categoria", "string", True), ("etiqueta", "string", False), ("orden", "int64", True)]),
    "Sel Categoría filas": (f'UNION(SELECTCOLUMNS(FILTER(dim_categoria, dim_categoria[categoria] IN {CATS}), "categoria", dim_categoria[categoria], '
                            f'"etiqueta", dim_categoria[categoria], "orden", dim_categoria[orden]), ROW("categoria", "TOTAL", "etiqueta", "Todas", "orden", 99))',
                            [("categoria", "string", True), ("etiqueta", "string", False), ("orden", "int64", True)]),
    "Sel Indicador D2": ('VAR ids = DATATABLE("indicador_id", STRING, "orden", INTEGER, {{"3.2", 1}, {"3.2b", 2}, {"3.3", 3}, {"3.3b", 4}, {"3.3c", 5}, {"3.3d", 6}, {"3.4", 7}, {"3.4b", 8}})\n'
                         'RETURN ADDCOLUMNS(ids, "etiqueta", [indicador_id] & " " & LOOKUPVALUE(dim_indicador[nombre], dim_indicador[indicador_id], [indicador_id]))',
                         [("indicador_id", "string", True), ("orden", "int64", True), ("etiqueta", "string", False)]),
    "Indicadores D2 filas": ('VAR ids = DATATABLE("indicador_id", STRING, "orden", INTEGER, {{"3.2", 1}, {"3.2b", 2}, {"3.3", 3}, {"3.3b", 4}, {"3.3c", 5}, {"3.3d", 6}, {"3.4", 7}, {"3.4b", 8}})\n'
                             'RETURN ADDCOLUMNS(ids, "etiqueta", [indicador_id] & " " & LOOKUPVALUE(dim_indicador[nombre], dim_indicador[indicador_id], [indicador_id]))',
                             [("indicador_id", "string", True), ("orden", "int64", True), ("etiqueta", "string", False)]),
    "Sel Año D3": ('VAR a = DISTINCT(SELECTCOLUMNS(FILTER(fact_indicador_muni, fact_indicador_muni[indicador_id] = "3.5" && fact_indicador_muni[valido]), "anio", fact_indicador_muni[anio]))\n'
                   'VAR b = ADDCOLUMNS(a, "es_parcial", LOOKUPVALUE(dim_anio[es_parcial], dim_anio[anio], [anio]))\n'
                   'RETURN UNION(ROW("anio", BLANK(), "es_parcial", FALSE(), "opcion", "Último año completo", "orden", 0),\n'
                   '    SELECTCOLUMNS(b, "anio", [anio], "es_parcial", [es_parcial], "opcion", FORMAT([anio], "0") & IF([es_parcial], " (en curso, parcial)", ""), "orden", 10000 - [anio]))',
                   [("anio", "int64", True), ("es_parcial", "boolean", True), ("opcion", "string", False), ("orden", "int64", True)]),
    "Sel Práctica D4": ('VAR p = DISTINCT(SELECTCOLUMNS(FILTER(mart_practicas_capacidad, mart_practicas_capacidad[tipo_muni] = "Todos"), "fuente", mart_practicas_capacidad[fuente], "practica", mart_practicas_capacidad[practica], "etiqueta", mart_practicas_capacidad[etiqueta]))\n'
                        'RETURN ADDCOLUMNS(p, "opcion", [fuente] & " · " & [etiqueta])',
                        [("fuente", "string", True), ("practica", "string", True), ("etiqueta", "string", True), ("opcion", "string", False)]),
    "Prácticas filas": ('VAR p = DISTINCT(SELECTCOLUMNS(FILTER(mart_practicas_capacidad, mart_practicas_capacidad[tipo_muni] = "Todos"), "fuente", mart_practicas_capacidad[fuente], "practica", mart_practicas_capacidad[practica], "etiqueta", mart_practicas_capacidad[etiqueta]))\n'
                        'RETURN ADDCOLUMNS(p, "opcion", [fuente] & " · " & [etiqueta], "corta", VAR e = SUBSTITUTE([etiqueta], "Procedimiento: ", "") RETURN UPPER(LEFT(e, 1)) & MID(e, 2, 200))',
                        [("fuente", "string", True), ("practica", "string", True), ("etiqueta", "string", True), ("opcion", "string", False), ("corta", "string", False)]),
    "Sel Año D5": ('DISTINCT(SELECTCOLUMNS(mart_cobranza_capacidad, "anio", mart_cobranza_capacidad[anio]))',
                   [("anio", "int64", False)]),
    "Sel Grupo D5": ('DATATABLE("grupo", STRING, "etiqueta", STRING, "orden", INTEGER, {{"A-E", "A–E juntas", 0}, {"A", "Categoría A", 1}, {"B", "Categoría B", 2}, {"C", "Categoría C", 3}, {"D", "Categoría D", 4}, {"E", "Categoría E", 5}})',
                     [("grupo", "string", True), ("etiqueta", "string", False), ("orden", "int64", True)]),
    "Sel Indicador D5": ('DATATABLE("indicador_id", STRING, "etiqueta", STRING, {{"3.6", "3.6 Peso del predial en lo recaudado"}, {"3.7", "3.7 Predial por trabajador tributario"}})',
                         [("indicador_id", "string", True), ("etiqueta", "string", False)]),
    "Tercil": ('DATATABLE("nivel", STRING, "orden", INTEGER, {{"bajo", 1}, {"medio", 2}, {"alto", 3}})',
               [("nivel", "string", False), ("orden", "int64", True)]),
    "consistencia_predial": ('VAR s = SELECTCOLUMNS(fact_siaf_muni_anio, "sec_ejec", fact_siaf_muni_anio[sec_ejec] & "", "anio", fact_siaf_muni_anio[anio] + 0, "siaf", fact_siaf_muni_anio[recaudado_predial_siaf], "categoria", fact_siaf_muni_anio[categoria])\n'
                             'VAR p = SELECTCOLUMNS(FILTER(fact_indicador_muni, fact_indicador_muni[indicador_id] = "3.6"), "sec_ejec", fact_indicador_muni[sec_ejec] & "", "anio", fact_indicador_muni[anio] + 0, "sismepre", fact_indicador_muni[numerador])\n'
                             'VAR j = FILTER(NATURALINNERJOIN(s, p), [sismepre] > 0 && [siaf] > 0)\n'
                             'RETURN ADDCOLUMNS(j, "ratio", [siaf] / [sismepre])',
                             [("sec_ejec", "string", False), ("anio", "int64", False), ("siaf", "double", False),
                              ("categoria", "string", False), ("sismepre", "double", False), ("ratio", "double", False)]),
    "hallazgos": ('SELECTCOLUMNS(FILTER(dq_checks, dq_checks[es_ultimo] && dq_checks[estado] IN {"ALERTA", "ERROR"}), "capa", dq_checks[capa], "objeto", dq_checks[objeto], "control", dq_checks[control], "estado", dq_checks[estado], "observado", dq_checks[observado], "esperado", dq_checks[esperado], "detalle", LEFT(dq_checks[detalle], 220))',
                  [("capa", "string", False), ("objeto", "string", False), ("control", "string", False), ("estado", "string", False),
                   ("observado", "double", False), ("esperado", "double", False), ("detalle", "string", False)]),
    "ingesta_ultima": ('VAR ej = FILTER(ingesta_ejecuciones, ingesta_ejecuciones[resultado] <> "SOLO_DESCUBRIMIENTO")\n'
                       'VAR ultimo = MAXX(TOPN(1, ej, ingesta_ejecuciones[inicio], DESC), ingesta_ejecuciones[run_id])\n'
                       'RETURN SELECTCOLUMNS(FILTER(ingesta_carga, ingesta_carga[run_id] = ultimo), "fuente", ingesta_carga[fuente], "archivo", ingesta_carga[archivo], "metodo", ingesta_carga[metodo_obtencion], "estado", ingesta_carga[estado], "MB", ROUND(ingesta_carga[bytes] / 1000000, 1), "filas", ingesta_carga[filas], "segundos", ingesta_carga[segundos], "sha256", LEFT(ingesta_carga[sha256], 12))',
                       [("fuente", "string", False), ("archivo", "string", False), ("metodo", "string", False), ("estado", "string", False),
                        ("MB", "double", False), ("filas", "int64", False), ("segundos", "double", False), ("sha256", "string", False)]),
}
ORDENAR_POR = {("Sel Año D1", "opcion"): "orden", ("Sel Año D3", "opcion"): "orden",
               ("Sel Categoría", "etiqueta"): "orden", ("Sel Categoría filas", "etiqueta"): "orden",
               ("Sel Indicador D2", "etiqueta"): "orden", ("Indicadores D2 filas", "etiqueta"): "orden",
               ("Sel Grupo D5", "etiqueta"): "orden", ("Tercil", "nivel"): "orden",
               ("Cat A-G", "categoria"): "orden", ("Sel Categoría D1", "categoria"): "orden"}
FORMATO_COL = {("Sel Año D1", "anio"): "0", ("Sel Año D3", "anio"): "0", ("Sel Año D5", "anio"): "0",
               ("dim_anio", "anio"): "0", ("consistencia_predial", "anio"): "0", ("ingesta_ultima", "MB"): "#,0.0",
               ("ingesta_ultima", "filas"): "#,0", ("ingesta_ultima", "segundos"): "#,0.0",
               ("hallazgos", "observado"): "#,0.####", ("hallazgos", "esperado"): "#,0.####",
               ("controles_documento", "observado"): "#,0.###", ("controles_documento", "referencia_documento"): "#,0.###"}
RELACIONES = [("fact_siaf_muni_anio", "anio", "dim_anio", "anio")]

# --- medidas -----------------------------------------------------------------------
PCT, NUM, DEC2, ENT, MILL = "0.0%", "#,0", "0.00", "0", "#,0"
MEDIDAS: list[tuple[str, str, str, str]] = []   # (carpeta, nombre, formato, dax)
NOMBRES_MEDIDAS: set[str] = set()


def medida(carpeta, nombre, formato, dax):
    MEDIDAS.append((carpeta, nombre, formato, dax.strip()))
    NOMBRES_MEDIDAS.add(nombre)


def Q(s):
    return '"' + s + '"'


def RES(campo, ind, anio, cat):
    return (f"CALCULATE(MAX(fact_indicador_resumen[{campo}]), fact_indicador_resumen[indicador_id] = {ind}, "
            f"fact_indicador_resumen[anio] = {anio}, fact_indicador_resumen[categoria] = {cat}, fact_indicador_resumen[tipo_muni] = \"Todos\")")


# categoría según el contexto: eje A–G > fila de tabla > filtro de la página (vacío = TOTAL)
CAT = """VAR c = SWITCH(TRUE(),
    ISINSCOPE('Cat A-G'[categoria]), SELECTEDVALUE('Cat A-G'[categoria]),
    ISINSCOPE('Sel Categoría filas'[etiqueta]), SELECTEDVALUE('Sel Categoría filas'[categoria]),
    SELECTEDVALUE('Sel Categoría'[categoria], "TOTAL"))"""


def medidas_d1():
    F = "D1 SIAF"
    medida(F, "D1 Año", ENT, """
VAR def = MAXX(FILTER(ALL('Sel Año D1'), NOT 'Sel Año D1'[es_parcial]), 'Sel Año D1'[anio])
VAR s = SELECTEDVALUE('Sel Año D1'[anio])
RETURN IF(ISBLANK(s), def, s)""")
    filtro_cat = ("VAR c = SELECTEDVALUE('Sel Categoría D1'[categoria])\n"
                  "RETURN CALCULATE({x}, FILTER(ALL(fact_siaf_muni_anio[categoria]), ISBLANK(c) || fact_siaf_muni_anio[categoria] = c))")
    for nom, campo in (("PIA", "pia"), ("PIM", "pim"), ("Recaudado", "recaudado"), ("PIM sin financiamiento", "pim_sf"),
                       ("Recaudado sin financiamiento", "recaudado_sf")):
        medida(F, f"D1 {nom} serie", NUM, filtro_cat.format(x=f"SUM(fact_siaf_muni_anio[{campo}])"))
    medida(F, "D1 Entidades serie", NUM, filtro_cat.format(x="DISTINCTCOUNT(fact_siaf_muni_anio[sec_ejec])"))
    medida(F, "D1 Ejecución serie", PCT, "DIVIDE([D1 Recaudado serie], [D1 PIM serie])")
    medida(F, "D1 Alcanzan PIM serie", PCT, """
VAR c = SELECTEDVALUE('Sel Categoría D1'[categoria])
VAR t = FILTER(fact_siaf_muni_anio, fact_siaf_muni_anio[pim] > 0 && (ISBLANK(c) || fact_siaf_muni_anio[categoria] = c))
RETURN DIVIDE(COUNTROWS(FILTER(t, fact_siaf_muni_anio[recaudado] >= fact_siaf_muni_anio[pim])) + 0, COUNTROWS(t))""")
    medida(F, "D1 PIM serie (millones)", MILL, "DIVIDE([D1 PIM serie], 1000000)")
    medida(F, "D1 Recaudado serie (millones)", MILL, "DIVIDE([D1 Recaudado serie], 1000000)")
    medida(F, "D1 Meta 100%", PCT, "IF(ISBLANK([D1 PIM serie]), BLANK(), 1)")
    for nom, fmt in (("PIA", NUM), ("PIM", NUM), ("Recaudado", NUM), ("Entidades", NUM), ("Ejecución", PCT),
                     ("Alcanzan PIM", PCT), ("PIM sin financiamiento", NUM), ("Recaudado sin financiamiento", NUM)):
        medida(F, f"D1 {nom}", fmt, f"VAR a = [D1 Año]\nRETURN CALCULATE([D1 {nom} serie], dim_anio[anio] = a)")
    medida(F, "D1 Ejecución año anterior", PCT, "VAR a = [D1 Año]\nRETURN CALCULATE([D1 Ejecución serie], dim_anio[anio] = a - 1)")
    medida(F, "D1 Recaudado año anterior", NUM, "VAR a = [D1 Año]\nRETURN CALCULATE([D1 Recaudado serie], dim_anio[anio] = a - 1)")
    medida(F, "D1 Recaudado (millones)", MILL, "DIVIDE([D1 Recaudado], 1000000)")
    medida(F, "D1 PIM (millones)", MILL, "DIVIDE([D1 PIM], 1000000)")
    medida(F, "D1 Brecha PIM - recaudado (millones)", MILL, "DIVIDE([D1 PIM] - [D1 Recaudado], 1000000)")
    medida(F, "D1 Mediana ejecución", PCT, f"""
VAR a = [D1 Año]
VAR c = IF(ISINSCOPE('Cat A-G'[categoria]), SELECTEDVALUE('Cat A-G'[categoria]), SELECTEDVALUE('Sel Categoría D1'[categoria], "TOTAL"))
RETURN {RES("A", '"3.1"', "a", "c")}""")
    medida(F, "D1 Txt ejecución", "", """
VAR e = [D1 Ejecución año anterior]
RETURN IF(ISBLANK(e), "", "año anterior: " & FORMAT(e, "0.0%"))""")
    medida(F, "D1 Txt recaudado", "", """
VAR r = [D1 Recaudado año anterior]
RETURN IF(ISBLANK(r), "", "año anterior: S/ " & FORMAT(r / 1000000, "#,0") & " M")""")
    medida(F, "D1 Txt PIM", "", "\"PIA: S/ \" & FORMAT(DIVIDE([D1 PIA], 1000000), \"#,0\") & \" M\"")
    medida(F, "D1 Txt entidades", "", "\"n = \" & FORMAT([D1 Entidades], \"#,0\") & \" entidades\"")
    medida(F, "D1 Contexto", "", """
VAR a = [D1 Año]
VAR c = SELECTEDVALUE('Sel Categoría D1'[categoria], "todas las categorías")
VAR parcial = LOOKUPVALUE(dim_anio[es_parcial], dim_anio[anio], a)
VAR mes = LOOKUPVALUE(dim_anio[mes_max_siaf], dim_anio[anio], a)
RETURN "Año " & a & " · " & IF(c = "todas las categorías", c, "categoría " & c)
    & IF(ISBLANK(SELECTEDVALUE('Sel Año D1'[anio])), " (último año completo)", "")
    & IF(parcial, " · AVISO: " & a & " es el año en curso, datos hasta el mes " & mes & " (no comparar con años completos)", "")""")


def medidas_d2():
    F = "D2 RENAMU"
    anio = 'CALCULATE(MAX(fact_indicador_resumen[anio]), fact_indicador_resumen[indicador_id] = "3.2")'
    for ind in ("3.2", "3.3", "3.4", "3.2b", "3.3b"):
        for campo, fmt in (("A", PCT), ("C", PCT), ("n", NUM)):
            medida(F, f"D2 {ind} {campo}", fmt, f"{CAT}\nVAR a = {anio}\nRETURN {RES(campo, Q(ind), 'a', 'c')}")
    for campo, fmt in (("A", PCT), ("C", PCT), ("P", PCT)):
        medida(F, f"D2 Indicador {campo}", fmt,
               f"{CAT}\nVAR a = {anio}\nVAR i = SELECTEDVALUE('Sel Indicador D2'[indicador_id], \"3.2\")\nRETURN {RES(campo, 'i', 'a', 'c')}")
    for campo, fmt in (("n", NUM), ("A", PCT), ("C", PCT), ("P", PCT), ("agregado", PCT)):
        medida(F, f"D2 Fila {campo}", fmt,
               f"{CAT}\nVAR a = {anio}\nVAR i = SELECTEDVALUE('Indicadores D2 filas'[indicador_id])\nRETURN {RES(campo, 'i', 'a', 'c')}")
    for tipo in ("ingreso", "gasto"):
        medida(F, f"D2 % {tipo}", PCT, f"""
VAR c = SELECTEDVALUE('Sel Categoría filas'[categoria])
RETURN CALCULATE(SUM(mart_composicion[pct_agregado]), mart_composicion[tipo] = "{tipo}", mart_composicion[categoria] = c)""")
    medida(F, "D2 Fórmula", "", """
VAR i = SELECTEDVALUE('Sel Indicador D2'[indicador_id], "3.2")
RETURN i & " " & LOOKUPVALUE(dim_indicador[nombre], dim_indicador[indicador_id], i) & " · fórmula: " & LOOKUPVALUE(dim_indicador[formula], dim_indicador[indicador_id], i)""")
    medida(F, "D2 Contexto", "", f"""
{CAT}
RETURN "RENAMU 2022, finanzas " & {anio} & " · " & IF(c = "TOTAL", "todas las categorías (A–G)", "categoría " & c)""")
    for ind in ("3.2", "3.3", "3.4"):
        medida(F, f"D2 Txt {ind}", "", f"IF(ISBLANK([D2 {ind} C]), \"meta C: por categoría\", \"meta C \" & FORMAT([D2 {ind} C], \"0.0%\")) & \" · n = \" & FORMAT([D2 {ind} n], \"#,0\")")


def medidas_d3():
    F = "D3 Cobranza"
    medida(F, "D3 Año", ENT, """
VAR def = IF(COUNTROWS(FILTER(ALL('Sel Año D3'), 'Sel Año D3'[anio] = 2021)) > 0, 2021,
    MAXX(FILTER(ALL('Sel Año D3'), NOT 'Sel Año D3'[es_parcial]), 'Sel Año D3'[anio]))
VAR s = SELECTEDVALUE('Sel Año D3'[anio])
RETURN IF(ISBLANK(s), def, s)""")
    for campo, fmt in (("n", NUM), ("A", PCT), ("C", PCT), ("P", PCT), ("agregado", PCT), ("latencia", PCT),
                       ("p25", PCT), ("p75", PCT), ("pct_verde", PCT), ("pct_ambar", PCT), ("pct_rojo", PCT)):
        medida(F, f"D3 {campo}", fmt, f"{CAT}\nVAR a = [D3 Año]\nRETURN {RES(campo, Q('3.5'), 'a', 'c')}")
    medida(F, "D3 A serie", PCT, f"""
VAR a = SELECTEDVALUE(dim_anio[anio])
VAR c = SELECTEDVALUE('Cat A-G'[categoria])
RETURN {RES("A", '"3.5"', "a", "c")}""")
    filas = f"""{CAT}
VAR a = [D3 Año]
VAR t = FILTER(fact_indicador_muni, fact_indicador_muni[indicador_id] = "3.5" && fact_indicador_muni[anio] = a
    && IF(c = "TOTAL", fact_indicador_muni[categoria] IN {CATS}, fact_indicador_muni[categoria] = c))"""
    medida(F, "D3 Reportan", NUM, filas + "\nRETURN COUNTROWS(t) + 0")
    medida(F, "D3 Excluidas mayor 150", NUM, filas + '\nRETURN COUNTROWS(FILTER(t, fact_indicador_muni[motivo_exclusion] = "cobranza_mayor_150pct")) + 0')
    medida(F, "D3 Sin emisión", NUM, filas + '\nRETURN COUNTROWS(FILTER(t, fact_indicador_muni[motivo_exclusion] = "sin_emision")) + 0')
    medida(F, "D3 Municipalidades", NUM, f"""{CAT}
RETURN COUNTROWS(FILTER(dim_municipalidad, dim_municipalidad[en_siaf] && (c = "TOTAL" || dim_municipalidad[categoria] = c))) + 0""")
    medida(F, "D3 Meta tarjeta", "", f"""{CAT}
RETURN IF(c = "TOTAL", "por categoría", FORMAT([D3 C], "0.0%"))""")
    medida(F, "D3 Txt meta", "", f"""{CAT}
RETURN IF(c = "TOTAL", "cada categoría tiene su meta", "A + ½ (P − A) de la categoría")""")
    medida(F, "D3 Txt cobertura", "", "FORMAT([D3 Reportan], \"#,0\") & \" de \" & FORMAT([D3 Municipalidades], \"#,0\")")
    medida(F, "D3 Txt n", "", "\"n = \" & FORMAT([D3 n] + 0, \"#,0\") & \" municipalidades válidas\"")
    medida(F, "D3 Contexto", "", f"""{CAT}
VAR a = [D3 Año]
VAR parcial = LOOKUPVALUE(dim_anio[es_parcial], dim_anio[anio], a)
RETURN "Año " & a & IF(ISBLANK(SELECTEDVALUE('Sel Año D3'[anio])), " (último año completo)", "") & " · "
    & IF(c = "TOTAL", "todas las categorías (A–G)", "categoría " & c)
    & IF(parcial, " · AVISO: " & a & " es el año en curso (parcial)", "")
    & IF([D3 n] + 0 = 0, " · AVISO: la categoría " & c & " no tiene municipalidades con emisión predial reportada en " & a, "")""")


def medidas_d4():
    F = "D4 Capacidad"
    anio = 'CALCULATE(MAX(fact_indicador_resumen[anio]), fact_indicador_resumen[indicador_id] = "3.9")'
    for ind in ("3.9", "3.9a", "3.9b"):
        for campo, fmt in (("A", DEC2 if ind == "3.9" else "0%"), ("n", NUM)):
            medida(F, f"D4 {ind} {campo}", fmt, f"{CAT}\nVAR a = {anio}\nRETURN {RES(campo, Q(ind), 'a', 'c')}")
    practica = """VAR op = IF(ISCROSSFILTERED('Prácticas filas'), SELECTEDVALUE('Prácticas filas'[opcion]),
    IF(HASONEVALUE('Sel Práctica D4'[opcion]), VALUES('Sel Práctica D4'[opcion]), MINX(ALL('Sel Práctica D4'), 'Sel Práctica D4'[opcion])))
VAR f = CALCULATE(MAX('Sel Práctica D4'[fuente]), ALL('Sel Práctica D4'), 'Sel Práctica D4'[opcion] = op)
VAR p = CALCULATE(MAX('Sel Práctica D4'[practica]), ALL('Sel Práctica D4'), 'Sel Práctica D4'[opcion] = op)"""
    for campo, fmt in (("pct_si", "0%"), ("n", NUM)):
        medida(F, f"D4 Práctica {campo}", fmt, f"""{CAT}
{practica}
RETURN CALCULATE(MAX(mart_practicas_capacidad[{campo}]), mart_practicas_capacidad[tipo_muni] = "Todos",
    mart_practicas_capacidad[fuente] = f, mart_practicas_capacidad[practica] = p, mart_practicas_capacidad[categoria] = c)""")
    medida(F, "D4 Práctica elegida", "", """
VAR op = IF(HASONEVALUE('Sel Práctica D4'[opcion]), VALUES('Sel Práctica D4'[opcion]), MINX(ALL('Sel Práctica D4'), 'Sel Práctica D4'[opcion]))
VAR f = CALCULATE(MAX('Sel Práctica D4'[fuente]), ALL('Sel Práctica D4'), 'Sel Práctica D4'[opcion] = op)
RETURN op & IF(f = "SISMEPRE", " · cuestionario aplicación " & [D4 Año] & " (solo municipalidades con meta predial: A–E)", " · RENAMU 2022 (A–G)")""")
    medida(F, "D4 Año", ENT, anio)
    medida(F, "D4 Txt práctica", "", "\"n = \" & FORMAT([D4 Práctica n], \"#,0\")")
    medida(F, "D4 Contexto", "", f"""{CAT}
RETURN "Índice de capacidad, aplicación " & {anio} & " · " & IF(c = "TOTAL", "todas las categorías (A–G)", "categoría " & c)""")
    medida(F, "D4 Txt 3.9b", "", "IF([D4 3.9b n] + 0 = 0, \"sin cuestionario\", \"n = \" & FORMAT([D4 3.9b n], \"#,0\") & \" respondieron\")")


def medidas_d5():
    F = "D5 Capacidad y cobranza"
    medida(F, "D5 Año", ENT, """
VAR def = IF(COUNTROWS(FILTER(ALL('Sel Año D5'), 'Sel Año D5'[anio] = 2021)) > 0, 2021, MAXX(ALL('Sel Año D5'), 'Sel Año D5'[anio]))
RETURN IF(HASONEVALUE('Sel Año D5'[anio]), VALUES('Sel Año D5'[anio]), def)""")
    medida(F, "D5 Grupo", "", "SELECTEDVALUE('Sel Grupo D5'[grupo], \"A-E\")")
    medida(F, "D5 Indicador", "", "SELECTEDVALUE('Sel Indicador D5'[indicador_id], \"3.6\")")

    def mc(campo, nivel):
        return (f"VAR a = [D5 Año]\nVAR g = [D5 Grupo]\nVAR nv = {nivel}\n"
                f"RETURN CALCULATE(MAX(mart_cobranza_capacidad[{campo}]), mart_cobranza_capacidad[anio] = a, "
                f"mart_cobranza_capacidad[categoria] = g, mart_cobranza_capacidad[nivel] = nv)")
    for campo, nom, fmt in (("mediana_cobranza", "Mediana", PCT), ("n", "n", NUM), ("indice_min", "Índice mín", DEC2),
                            ("indice_max", "Índice máx", DEC2)):
        medida(F, f"D5 {nom} tercil", fmt, mc(campo, "SELECTEDVALUE(Tercil[nivel])"))
        if campo in ("mediana_cobranza", "n"):
            for nv in ("bajo", "medio", "alto"):
                medida(F, f"D5 {nom} {nv}", fmt, mc(campo, f'"{nv}"'))
    for amb, nom in (("A-E", "A-E"), ("A-E con cuestionario", "con cuestionario")):
        for campo, fmt in (("rho", DEC2), ("n", NUM)):
            medida(F, f"D5 {campo} {nom}", fmt, f"""
VAR a = [D5 Año]
RETURN CALCULATE(MAX(mart_correlacion_capacidad[{campo}]), mart_correlacion_capacidad[anio] = a, mart_correlacion_capacidad[ambito] = "{amb}")""")
    kc = """VAR g = [D5 Grupo]
VAR c = IF(ISINSCOPE('Cat A-G'[categoria]), SELECTEDVALUE('Cat A-G'[categoria]), IF(g = "A-E", "TOTAL", g))
VAR a = [D5 Año]
VAR i = [D5 Indicador]"""
    MEDIDAS.append((F, "D5 Indicador mediana", "@dinamico", f"{kc}\nRETURN {RES('A', 'i', 'a', 'c')}"))
    NOMBRES_MEDIDAS.add("D5 Indicador mediana")
    medida(F, "D5 Indicador n", NUM, f"{kc}\nRETURN {RES('n', 'i', 'a', 'c')}")
    pts = """VAR a = [D5 Año]
VAR g = [D5 Grupo]
RETURN CALCULATE({x}, fact_cobranza_capacidad_muni[anio] = a,
    FILTER(ALL(fact_cobranza_capacidad_muni[categoria]), g = "A-E" || fact_cobranza_capacidad_muni[categoria] = g))"""
    medida(F, "D5 Punto índice", DEC2, pts.format(x="MAX(fact_cobranza_capacidad_muni[indice])"))
    medida(F, "D5 Punto cobranza", PCT, pts.format(x="MAX(fact_cobranza_capacidad_muni[cobranza])"))
    medida(F, "D5 n puntos", NUM, pts.format(x="COUNTROWS(fact_cobranza_capacidad_muni)"))
    medida(F, "D5 Txt rho", "", "\"n = \" & FORMAT([D5 n A-E], \"#,0\") & \" · con cuestionario: \" & FORMAT([D5 rho con cuestionario], \"0.00\")")
    for nv in ("bajo", "medio", "alto"):
        medida(F, f"D5 Txt {nv}", "", f"\"n = \" & FORMAT([D5 n {nv}] + 0, \"#,0\")")
    medida(F, "D5 Txt indicador", "", """
VAR g = [D5 Grupo]
RETURN [D5 Indicador] & " · n = " & FORMAT([D5 Indicador n] + 0, "#,0") & " · " & IF(g = "A-E", "todas", "categoría " & g)""")
    medida(F, "D5 Contexto", "", """
VAR g = [D5 Grupo]
VAR t = IF(g = "A-E", "entre todas las A–E", "dentro de la categoría " & g)
RETURN "Año " & [D5 Año] & " · terciles = 3 grupos del mismo tamaño ordenando por el índice 3.9 " & t
    & " · índice: bajo " & FORMAT(CALCULATE([D5 Índice mín tercil], Tercil[nivel] = "bajo"), "0.00") & "–" & FORMAT(CALCULATE([D5 Índice máx tercil], Tercil[nivel] = "bajo"), "0.00")
    & ", alto " & FORMAT(CALCULATE([D5 Índice mín tercil], Tercil[nivel] = "alto"), "0.00") & "–" & FORMAT(CALCULATE([D5 Índice máx tercil], Tercil[nivel] = "alto"), "0.00")
    & " · " & FORMAT([D5 n puntos], "#,0") & " municipalidades con cobranza válida e índice\"""")


def medidas_d6():
    F = "D6 Calidad"
    renamu = "CALCULATE(COUNTROWS(dim_municipalidad), dim_municipalidad[en_renamu] = TRUE(){extra}) + 0"
    medida(F, "D6 RENAMU total", NUM, renamu.format(extra=""))
    medida(F, "D6 RENAMU con categoría", NUM, renamu.format(extra=', dim_municipalidad[categoria] <> "SIN"'))
    medida(F, "D6 % con categoría", PCT, "DIVIDE([D6 RENAMU con categoría], [D6 RENAMU total])")
    medida(F, "D6 RENAMU en SIAF", NUM, renamu.format(extra=", dim_municipalidad[en_siaf] = TRUE()"))
    medida(F, "D6 SIAF sin RENAMU", NUM,
           "CALCULATE(COUNTROWS(dim_municipalidad), dim_municipalidad[en_siaf] = TRUE(), dim_municipalidad[en_renamu] = FALSE()) + 0")
    medida(F, "D6 Municipalidades RENAMU", NUM, """
VAR c = SELECTEDVALUE(dim_categoria[categoria])
RETURN IF(ISINSCOPE(dim_categoria[categoria]),
    CALCULATE(COUNTROWS(dim_municipalidad), dim_municipalidad[en_renamu] = TRUE(), dim_municipalidad[categoria] = c),
    CALCULATE(COUNTROWS(dim_municipalidad), dim_municipalidad[en_renamu] = TRUE()))""")
    medida(F, "D6 n consistencia", NUM, "COUNTROWS(consistencia_predial)")
    medida(F, "D6 Mediana SIAF/SISMEPRE", DEC2, "MEDIAN(consistencia_predial[ratio])")
    medida(F, "D6 % a 10%", PCT, "DIVIDE(COUNTROWS(FILTER(consistencia_predial, ABS(consistencia_predial[ratio] - 1) <= 0.10)), COUNTROWS(consistencia_predial))")
    parcial = "LOOKUPVALUE(dim_anio[es_parcial], dim_anio[anio], SELECTEDVALUE(consistencia_predial[anio]))"
    medida(F, "D6 Mediana SIAF/SISMEPRE (años completos)", DEC2, f"IF({parcial}, BLANK(), [D6 Mediana SIAF/SISMEPRE])")
    medida(F, "D6 % a 10% (años completos)", PCT, f"IF({parcial}, BLANK(), [D6 % a 10%])")
    medida(F, "D6 % a 5%", PCT, "DIVIDE(COUNTROWS(FILTER(consistencia_predial, ABS(consistencia_predial[ratio] - 1) <= 0.05)), COUNTROWS(consistencia_predial))")
    medida(F, "D6 % a 5% (años completos)", PCT, f"IF({parcial}, BLANK(), [D6 % a 5%])")
    medida(F, "D6 Categoría", "", "SELECTEDVALUE('Sel Categoría'[categoria], \"TOTAL\")")
    cruce = ("CALCULATE({m}, consistencia_predial[anio] = 2021, "
             "FILTER(ALL(consistencia_predial[categoria]), [D6 Categoría] = \"TOTAL\" || consistencia_predial[categoria] = [D6 Categoría]))")
    medida(F, "D6 Cruce n", NUM, cruce.format(m="COUNTROWS(consistencia_predial)") + " + 0")
    medida(F, "D6 Cruce % a 5%", PCT, cruce.format(m="[D6 % a 5%]"))
    medida(F, "D6 Cruce mediana", DEC2, cruce.format(m="[D6 Mediana SIAF/SISMEPRE]"))
    medida(F, "D6 Txt cruce valor", "", "IF([D6 Cruce n] = 0, \"sin dato\", FORMAT([D6 Cruce % a 5%], \"0.0%\"))")
    medida(F, "D6 Txt cruce detalle", "", "\"n = \" & FORMAT([D6 Cruce n], \"#,0\") & IF([D6 Cruce n] = 0, \" con predial en ambas\", \" · mediana \" & FORMAT([D6 Cruce mediana], \"0.00\"))")
    medida(F, "D6 Municipalidades por origen", NUM,
           "CALCULATE(COUNTROWS(dim_municipalidad), dim_municipalidad[en_renamu] = TRUE(), "
           "FILTER(ALL(dim_municipalidad[categoria]), [D6 Categoría] = \"TOTAL\" || dim_municipalidad[categoria] = [D6 Categoría])) + 0")
    medida(F, "D6 Municipalidades elegida", NUM,
           "IF([D6 Categoría] = \"TOTAL\" || SELECTEDVALUE(dim_categoria[categoria]) = [D6 Categoría], [D6 Municipalidades RENAMU])")
    medida(F, "D6 Municipalidades otras", NUM,
           "IF([D6 Categoría] = \"TOTAL\" || SELECTEDVALUE(dim_categoria[categoria]) = [D6 Categoría], BLANK(), [D6 Municipalidades RENAMU])")
    dqv = "CALCULATE(MAX(dq_checks[{c}]), dq_checks[es_ultimo] = TRUE(), dq_checks[control] = \"{k}\")"
    medida(F, "D6 Rutas coinciden", PCT, dqv.format(c="observado", k="csv_vs_sismepre_misma_categoria"))
    medida(F, "D6 SISMEPRE filas en cero", PCT, dqv.format(c="observado", k="pct_filas_todo_cero"))
    medida(F, "D6 RENAMU celdas en blanco", PCT, dqv.format(c="observado", k="pct_celdas_en_blanco"))
    medida(F, "D6 Rutas iguales", NUM, f"""
VAR d = {dqv.format(c="detalle", k="csv_vs_sismepre_misma_categoria")}
VAR p = SEARCH(" de ", d, 1, 0)
RETURN IF(p > 0, VALUE(TRIM(LEFT(d, p - 1))))""")
    medida(F, "D6 Rutas comparadas", NUM, f"""
VAR d = {dqv.format(c="detalle", k="csv_vs_sismepre_misma_categoria")}
VAR p = SEARCH(" de ", d, 1, 0)
VAR r = MID(d, p + 4, 50)
VAR e = SEARCH(" ", r, 1, 0)
RETURN IF(p > 0 && e > 0, VALUE(LEFT(r, e - 1)))""")
    medida(F, "D6 Txt rutas", "", "FORMAT([D6 Rutas iguales], \"#,0\") & \" de \" & FORMAT([D6 Rutas comparadas], \"#,0\") & \" comparadas\"")
    medida(F, "D6 Controles total", NUM, "CALCULATE(COUNTROWS(dq_checks), dq_checks[es_ultimo] = TRUE(), REMOVEFILTERS(dq_checks[fuente], dq_checks[estado]))")
    medida(F, "D6 Txt controles", "", "FORMAT([D6 Controles total], \"#,0\") & \" controles; \" & FORMAT([D6 Hallazgos], \"#,0\") & \" en ALERTA o ERROR (INFO = informativo).\"")
    medida(F, "D6 Contexto", "", """
VAR f = CALCULATE([D6 Cruce n], 'Sel Categoría'[categoria] = "F", REMOVEFILTERS('Sel Categoría'))
VAR g = CALCULATE([D6 Cruce n], 'Sel Categoría'[categoria] = "G", REMOVEFILTERS('Sel Categoría'))
RETURN "Cruce por ubigeo: " & FORMAT([D6 RENAMU en SIAF], "#,0") & " de " & FORMAT([D6 RENAMU total], "#,0")
    & "; " & FORMAT([D6 RENAMU total] - [D6 RENAMU con categoría], "#,0")
    & " sin categoría; F y G sin predial comparable en 2021 (" & FORMAT(f, "#,0") & " y " & FORMAT(g, "#,0") & ")." """)
    medida(F, "D6 Txt C", "", "\"C tiene solo \" & FORMAT(CALCULATE(COUNTROWS(dim_municipalidad), dim_municipalidad[en_renamu] = TRUE(), dim_municipalidad[categoria] = \"C\"), \"#,0\") & \": se usan medianas y se declara el n.\"")
    medida(F, "D6 Hallazgos", NUM, "COUNTROWS(hallazgos) + 0")
    medida(F, "D6 Controles", NUM, "CALCULATE(COUNTROWS(dq_checks), dq_checks[es_ultimo] = TRUE())")
    ult = """VAR ej = FILTER(ingesta_ejecuciones, ingesta_ejecuciones[resultado] <> "SOLO_DESCUBRIMIENTO")
VAR u = TOPN(1, ej, ingesta_ejecuciones[inicio], DESC)"""
    medida(F, "D6 Última ingesta", "", f"{ult}\nRETURN MAXX(u, ingesta_ejecuciones[resultado])")
    medida(F, "D6 Txt última ingesta", "", f"""{ult}
RETURN MAXX(u, FORMAT(ingesta_ejecuciones[fin], "dd/mm/yyyy hh:nn") & " · " & FORMAT(ingesta_ejecuciones[archivos_descubiertos], "#,0") & " archivos · "
    & FORMAT(ingesta_ejecuciones[segundos], "#,0") & " s · " & FORMAT(ingesta_ejecuciones[gb_descargados], "0.00") & " GB")""")
    medida(F, "D6 Txt categoría", "", "FORMAT([D6 RENAMU con categoría], \"#,0\") & \" de \" & FORMAT([D6 RENAMU total], \"#,0\") & \" · \" & FORMAT([D6 RENAMU total] - [D6 RENAMU con categoría], \"#,0\") & \" sin categoría\"")
    medida(F, "D6 Txt cruce", "", "FORMAT([D6 RENAMU en SIAF], \"#,0\") & \" / \" & FORMAT([D6 RENAMU total], \"#,0\")")
    medida(F, "D6 Txt SIAF sin RENAMU", "", "FORMAT([D6 SIAF sin RENAMU], \"#,0\") & \" entidades SIAF sin RENAMU (distritos nuevos)\"")
    medida(F, "D6 Txt hallazgos", "", "\"controles en ALERTA o ERROR\" & IF(ISFILTERED(hallazgos[capa]), \" · capa \" & SELECTEDVALUE(hallazgos[capa]), \" · todas las capas\")")
    medida(F, "D6 Txt parciales", "", """
VAR p = CONCATENATEX(FILTER(dim_anio, dim_anio[es_parcial] && CONTAINS(consistencia_predial, consistencia_predial[anio], dim_anio[anio])), dim_anio[anio], ", ")
RETURN "≈ 1 = las dos fuentes dicen lo mismo. Barra = % de entidades a ±5 %." & IF(p = "", "", " Sin " & p & " (año parcial: las fuentes tienen distintos meses cargados).")""")


# ------------------------------------------------------------------ diseño del prototipo (PPT v3.9)
# categoría elegida en el filtro de botones de cualquier página (cada página tiene el suyo)
SEL_PAGINA = """VAR sel = COALESCE(SELECTEDVALUE('Sel Categoría'[categoria]), SELECTEDVALUE('Sel Categoría D1'[categoria]),
    IF(SELECTEDVALUE('Sel Grupo D5'[grupo]) <> "A-E", SELECTEDVALUE('Sel Grupo D5'[grupo])))"""


def extremos(expr_v, tabla="ALL('Cat A-G'[categoria])", col="'Cat A-G'[categoria]"):
    """DAX: tabla de categorías con su valor (sin vacíos) para buscar el mayor y el menor."""
    return (f"VAR t = FILTER(ADDCOLUMNS({tabla}, \"v\", VAR k = {col} RETURN {expr_v}), NOT ISBLANK([v]))\n"
            f"VAR mx = TOPN(1, t, [v], DESC)\nVAR mn = TOPN(1, t, [v], ASC)\n"
            f"VAR cmx = MAXX(mx, {col})\nVAR vmx = MAXX(mx, [v])\nVAR cmn = MAXX(mn, {col})\nVAR vmn = MAXX(mn, [v])")


def medidas_ppt():
    G = "Diseño"
    for nom, color in (("azul", "#2E6DB4"), ("teal", "#1E8C7E"), ("naranja", "#DD8A2E")):
        medida(G, f"Color fijo {nom}", "", f"\"{color}\"")
    for nom, color in (("azul", "#2E6DB4"), ("teal", "#1E8C7E"), ("naranja", "#DD8A2E")):
        medida(G, f"Color {nom}", "", f"""{SEL_PAGINA}
VAR x = COALESCE(SELECTEDVALUE('Cat A-G'[categoria]), SELECTEDVALUE(dim_categoria[categoria]))
RETURN IF(ISBLANK(sel) || sel = "TOTAL" || x = sel, "{color}", "#CBD5E0")""")

    # ---------------- D1
    F = "D1 SIAF"
    a22 = "CALCULATE({m}, dim_anio[anio] = 2022)"
    medida(F, "D1 Lbl ejecución", "", "\"Ejecución \" & [D1 Año]")
    medida(F, "D1 Lbl recaudado", "", "\"Recaudado \" & [D1 Año]")
    medida(F, "D1 Lbl PIM", "", "\"PIM \" & [D1 Año]")
    medida(F, "D1 Lbl PIA", "", "\"PIA \" & [D1 Año]")
    medida(F, "D1 Lbl diferencia", "", "\"Recaudado − PIM \" & [D1 Año]")
    for nom in ("Recaudado", "PIM", "PIA"):
        medida(F, f"D1 {nom} txt", "", f"IF(ISBLANK([D1 {nom}]), \"–\", \"S/ \" & FORMAT([D1 {nom}] / 1000000, \"#,0\") & \" M\")")
    medida(F, "D1 Ejecución 2022", PCT, a22.format(m="[D1 Ejecución serie]"))
    medida(F, "D1 Txt ejecución 2022", "", "\"Meta 100 % del PIM · 2022: \" & FORMAT([D1 Ejecución 2022], \"0.0%\")")
    medida(F, "D1 Primer año", ENT, "MINX(ALL(dim_anio), dim_anio[anio])")
    medida(F, "D1 Txt recaudado inicio", "", """
VAR a0 = [D1 Primer año]
RETURN a0 & ": S/ " & FORMAT(CALCULATE([D1 Recaudado serie], dim_anio[anio] = a0) / 1000000, "#,0") & " M\"""")
    for nom in ("PIM", "PIA"):
        medida(F, f"D1 Txt {nom} 2022", "", f"\"2022: S/ \" & FORMAT({a22.format(m=f'[D1 {nom} serie]')} / 1000000, \"#,0\") & \" M\"")
    medida(F, "D1 Diferencia (millones)", MILL, "DIVIDE([D1 Recaudado] - [D1 PIM], 1000000)")
    medida(F, "D1 Diferencia txt", "", """
VAR d = [D1 Diferencia (millones)]
RETURN IF(ISBLANK(d), "–", IF(d >= 0, "+", "−") & "S/ " & FORMAT(ABS(d), "#,0") & " M")""")
    medida(F, "D1 Desde supera", ENT, """
VAR a = [D1 Año]
VAR ultimo_bajo = MAXX(FILTER(ALL(dim_anio[anio]), dim_anio[anio] <= a && [D1 Recaudado serie] < [D1 PIM serie]), dim_anio[anio])
RETURN IF(ultimo_bajo = a, BLANK(), IF(ISBLANK(ultimo_bajo), [D1 Primer año], ultimo_bajo + 1))""")
    medida(F, "D1 Txt diferencia", "", """
VAR s = [D1 Desde supera]
RETURN "Meta 0 · " & IF(ISBLANK(s), "por debajo del PIM", "supera al PIM desde " & s)""")
    for nom in ("PIA", "PIM", "Recaudado"):
        medida(F, f"D1 {nom} mil M serie", "#,0.0", f"DIVIDE([D1 {nom} serie], 1000000000)")
    medida(F, "D1 PIM/PIA serie", "0.0", """
VAR c = SELECTEDVALUE('Sel Categoría D1'[categoria])
RETURN CALCULATE(DIVIDE(SUM(fact_siaf_muni_anio[pim]), SUM(fact_siaf_muni_anio[pia])), fact_siaf_muni_anio[pia] > 0,
    FILTER(ALL(fact_siaf_muni_anio[categoria]), ISBLANK(c) || fact_siaf_muni_anio[categoria] = c))""")
    medida(F, "D1 Subtítulo", "", """
VAR a = [D1 Año]
VAR c = SELECTEDVALUE('Sel Categoría D1'[categoria])
VAR s = [D1 Desde supera]
RETURN IF(ISBLANK(c), "La ejecución es ", "Categoría " & c & ": la ejecución es ") & FORMAT([D1 Ejecución], "0.0%") & " en " & a
    & IF(a <> 2022, " (2022: " & FORMAT([D1 Ejecución 2022], "0.0%") & ")", "")
    & IF(ISBLANK(s), "; el recaudado no alcanza al PIM.", "; el recaudado supera al PIM desde " & s & ".")""")
    medida(F, "D1 Meta", "", """
VAR u = MAXX(FILTER(ALL(dim_anio), NOT dim_anio[es_parcial]), dim_anio[anio])
RETURN "Dashboard 1 · Estratégico · indicador 3.1 · SIAF " & [D1 Primer año] & "–" & u""")
    medida(F, "D1 Nota filtro", "", """
VAR c = SELECTEDVALUE('Sel Categoría D1'[categoria])
RETURN IF(ISBLANK(c), "Sin selección = todas las categorías", "Categoría " & c & " (clic de nuevo para quitar)")""")
    medida(F, "D1 Txt quiebre", "", """
VAR s = [D1 Desde supera]
RETURN IF(ISBLANK(s), "El recaudado no alcanza al PIM en el año elegido.", "Desde " & s & " el recaudado supera al PIM (meta 100 %).")""")
    medida(F, "D1 Txt PIM/PIA", "", """
VAR t = ADDCOLUMNS(FILTER(ALL(dim_anio), NOT dim_anio[es_parcial]), "r", [D1 PIM/PIA serie])
VAR mx = TOPN(1, t, [r], DESC)
RETURN "Máximo de " & FORMAT(MAXX(mx, [r]), "0.0") & " en " & MAXX(mx, dim_anio[anio]) & "; solo entidades con PIA > 0.\"""")

    # ---------------- D2
    F = "D2 RENAMU"
    anio2 = 'CALCULATE(MAX(fact_indicador_resumen[anio]), fact_indicador_resumen[indicador_id] = "3.2")'
    for ind in ("3.2", "3.2b", "3.3", "3.3b", "3.4"):
        medida(F, f"D2 {ind} agregado", PCT, f"{CAT}\nVAR a = {anio2}\nRETURN {RES('agregado', Q(ind), 'a', 'c')}")
    for ind, extra in (("3.2", "rango"), ("3.2b", "composición, sin meta"), ("3.3", "rango"), ("3.3b", "composición"), ("3.4", "")):
        if extra == "rango":
            ex = extremos(RES("A", Q(ind), "a", "k"))
            cuerpo = (f"{CAT}\nVAR a = {anio2}\n{ex}\nRETURN IF(c = \"TOTAL\", \"Mediana: \" & cmx & \" \" & FORMAT(vmx, \"0.0%\") & \" · \" & cmn & \" \" & FORMAT(vmn, \"0.0%\"),"
                      f" \"Agregado · mediana \" & FORMAT([D2 {ind} A], \"0.0%\"))")
        else:
            cuerpo = f"\"Agregado · mediana \" & FORMAT([D2 {ind} A], \"0.0%\")" + (f" & \" · {extra}\"" if extra else "")
        medida(F, f"D2 Txt kpi {ind}", "", cuerpo)
    ex = extremos(RES("A", Q("3.2"), "a", "k"))
    medida(F, "D2 Subtítulo", "", f"""{CAT}
VAR a = {anio2}
{ex}
RETURN IF(c = "TOTAL", "La autonomía mediana va de " & FORMAT(vmx, "0.0%") & " en " & cmx & " a " & FORMAT(vmn, "0.0%") & " en " & cmn,
        "Categoría " & c & ": autonomía mediana de " & FORMAT([D2 3.2 A], "0.0%"))
    & "; la inversión pesa " & FORMAT([D2 3.3 agregado], "0.0%") & " del gasto.\"""")
    medida(F, "D2 Meta", "", f"\"Dashboard 2 · Analítico · indicadores 3.2, 3.3 y 3.4 · RENAMU 2022 (finanzas \" & {anio2} & \")\"")
    ex = extremos(RES("A", Q("3.3"), "a", "k"))
    medida(F, "D2 Txt 3.3 nota", "", f"""VAR a = {anio2}
{ex}
RETURN "Menor gasto de capital: " & cmn & " (" & FORMAT(vmn, "0.0%") & "); mayor: " & cmx & " (" & FORMAT(vmx, "0.0%") & ").\"""")
    medida(F, "D2 Txt 3.4 nota", "", f"""VAR a = {anio2}
VAR n = COUNTROWS(FILTER(ALL('Cat A-G'[categoria]), VAR k = 'Cat A-G'[categoria] RETURN {RES("A", Q("3.4"), "a", "k")} >= 1))
RETURN IF(n = 0, "Ninguna categoría llega a la meta de 100 %.", n & " de 7 categorías llegan a 100 %.")""")

    # ---------------- D3
    F = "D3 Cobranza"
    for campo in ("p10", "p90"):
        medida(F, f"D3 {campo}", PCT, f"{CAT}\nVAR a = [D3 Año]\nRETURN {RES(campo, Q('3.5'), 'a', 'c')}")
    medida(F, "D3 Lbl cobranza", "", "\"Cobranza corriente \" & [D3 Año]")
    medida(F, "D3 Meta C kpi", PCT, f"""{CAT}
RETURN IF(c = "TOTAL", [D3 A] + 0.5 * ([D3 P] - [D3 A]), [D3 C])""")
    medida(F, "D3 Lbl meta", "", f"{CAT}\nRETURN IF(c = \"TOTAL\", \"Meta nacional (C)\", \"Meta de la categoría (C)\")")
    medida(F, "D3 Txt cobranza", "", "IF([D3 n] + 0 = 0, \"sin municipalidades con dato\", \"Mediana · n = \" & FORMAT([D3 n], \"#,0\") & \" · agregado \" & FORMAT([D3 agregado], \"0.0%\"))")
    medida(F, "D3 Txt potencial", "", "\"Potencial (P) \" & FORMAT([D3 P], \"0.0%\")")
    medida(F, "D3 Dispersión", "", "IF([D3 n] + 0 = 0, \"sin dato\", FORMAT([D3 p10], \"0.0%\") & \" – \" & FORMAT([D3 p90], \"0.0%\"))")
    lat = extremos(RES("latencia", Q("3.5"), "a", "k"))
    medida(F, "D3 Latencia kpi", PCT, f"""{CAT}
VAR a = [D3 Año]
{lat}
RETURN IF(c = "TOTAL", vmx, [D3 latencia])""")
    medida(F, "D3 Lbl latencia", "", f"{CAT}\nRETURN IF(c = \"TOTAL\", \"Mayor latencia\", \"Latencia (categoría \" & c & \")\")")
    medida(F, "D3 Txt latencia", "", f"""{CAT}
VAR a = [D3 Año]
{lat}
RETURN IF(c = "TOTAL", "Categoría " & cmx & " · menor: " & cmn & " " & FORMAT(vmn, "0.0%"), "(C − A) / C: cuánto falta para la meta")""")
    nfg = "CALCULATE([D3 n] + 0, 'Sel Categoría'[categoria] = \"{k}\", REMOVEFILTERS('Sel Categoría'))"
    medida(F, "D3 n F y G", NUM, f"{nfg.format(k='F')} + {nfg.format(k='G')}")
    medida(F, "D3 Sin dato txt", "", "\"n = \" & FORMAT([D3 n F y G], \"#,0\")")
    medida(F, "D3 Sin predial", NUM, """
VAR a = [D3 Año]
RETURN COUNTROWS(FILTER(dim_municipalidad, dim_municipalidad[en_siaf])) -
    COUNTROWS(FILTER(fact_indicador_muni, fact_indicador_muni[indicador_id] = "3.5" && fact_indicador_muni[anio] = a))""")
    medida(F, "D3 Txt sin predial", "", "FORMAT([D3 Sin predial], \"#,0\") & \" municipalidades sin predial \" & [D3 Año]")
    sin_dato = ("VAR a = [D3 Año]\nRETURN CONCATENATEX(FILTER(ALL('Cat A-G'[categoria]), VAR k = 'Cat A-G'[categoria] RETURN "
                + RES("n", Q("3.5"), "a", "k") + " + 0 {op} 0), 'Cat A-G'[categoria], \"{sep}\", 'Cat A-G'[categoria], ASC)")
    medida(F, "D3 Categorías sin dato", "", sin_dato.format(op="=", sep=" y "))
    medida(F, "D3 Categorías con dato", "", sin_dato.format(op=">", sep=", "))
    a3 = extremos(RES("A", Q("3.5"), "a", "k"))
    medida(F, "D3 Subtítulo", "", f"""{CAT}
VAR a = [D3 Año]
{a3}
RETURN IF(c = "TOTAL", "La cobranza corriente mediana es " & FORMAT([D3 A], "0.0%") & " en " & a & ": de " & FORMAT(vmx, "0.0%") & " en " & cmx & " a " & FORMAT(vmn, "0.0%") & " en " & cmn & ".",
    IF([D3 n] + 0 = 0, "La categoría " & c & " no reporta emisión predial en " & a & ".",
       "Categoría " & c & ": cobranza corriente mediana " & FORMAT([D3 A], "0.0%") & " en " & a & " (meta " & FORMAT([D3 C], "0.0%") & ")."))""")
    medida(F, "D3 Meta", "", "\"Dashboard 3 · Táctico · indicador 3.5 · SISMEPRE \" & [D3 Año] & \" · categorías \" & [D3 Categorías con dato]")
    medida(F, "D3 Nota filtro", "", """
VAR s = [D3 Categorías sin dato]
RETURN IF(s = "", "Todas las categorías tienen dato en " & [D3 Año], s & " sin predial " & [D3 Año] & " (n = 0)")""")

    # ---------------- D4
    F = "D4 Capacidad"
    def pr(practica, campo="pct_si"):
        return (f"{CAT}\nRETURN CALCULATE(MAX(mart_practicas_capacidad[{campo}]), mart_practicas_capacidad[tipo_muni] = \"Todos\", "
                f"mart_practicas_capacidad[fuente] = \"RENAMU\", mart_practicas_capacidad[practica] = \"{practica}\", "
                f"mart_practicas_capacidad[categoria] = c)")
    for p in ("usa_srtm", "tiene_sist_renta", "personal_exclusivo", "area_coactiva", "pago_linea"):
        medida(F, f"D4 % {p}", PCT, pr(p))
    medida(F, "D4 n RENAMU", NUM, pr("usa_srtm", "n"))
    medida(F, "D4 Txt n RENAMU", "", "\"De \" & FORMAT([D4 n RENAMU], \"#,0\") & \" municipalidades\"")
    medida(F, "D4 Práctica % Sí", PCT, "[D4 Práctica pct_si]")
    ex = extremos(RES("A", Q("3.9a"), "a", "k"))
    medida(F, "D4 Subtítulo", "", f"""{CAT}
VAR a = CALCULATE(MAX(fact_indicador_resumen[anio]), fact_indicador_resumen[indicador_id] = "3.9")
{ex}
VAR bajas = CONCATENATEX(FILTER(t, [v] = vmn), 'Cat A-G'[categoria], ", ", 'Cat A-G'[categoria], ASC)
RETURN IF(c = "TOTAL", "Pocas", "Categoría " & c & ": pocas") & " usan el SRTM (" & FORMAT([D4 % usa_srtm], "0.0%") & ") o el pago en línea ("
    & FORMAT([D4 % pago_linea], "0.0%") & ")" & IF(c = "TOTAL", "; la brecha está en " & bajas & ".", ".")""")
    medida(F, "D4 Meta", "", "\"Dashboard 4 · Táctico · indicador 3.9 · RENAMU 2022 y cuestionario SISMEPRE \" & [D4 Año]")
    medida(F, "D4 Nota filtro", "", "\"Subíndice SISMEPRE solo A–E (n = \" & FORMAT(CALCULATE([D4 3.9b n], REMOVEFILTERS('Sel Categoría')), \"#,0\") & \")\"")
    medida(F, "D4 Txt SISMEPRE nota", "", f"""{CAT}
RETURN FORMAT([D4 3.9b n] + 0, "#,0") & " entidades" & IF(c = "TOTAL", ", categorías A a E.", " de la categoría " & c & ".")""")

    # ---------------- D5
    F = "D5 Capacidad y cobranza"
    medida(F, "D5 Txt rho kpi", "", "FORMAT([D5 rho con cuestionario], \"0.00\") & \" con cuestionario (n = \" & FORMAT([D5 n con cuestionario], \"#,0\") & \")\"")
    for nv in ("bajo", "alto"):
        medida(F, f"D5 Txt mediana {nv}", "", f"\"Mediana · n = \" & FORMAT([D5 n {nv}] + 0, \"#,0\")")
    kc = """VAR g = [D5 Grupo]
VAR c = IF(ISINSCOPE('Cat A-G'[categoria]), SELECTEDVALUE('Cat A-G'[categoria]), IF(g = "A-E", "TOTAL", g))
VAR a = [D5 Año]"""
    for ind in ("3.6", "3.7"):
        for campo, fmt in (("A", PCT if ind == "3.6" else NUM), ("n", NUM), ("agregado", PCT if ind == "3.6" else NUM)):
            medida(F, f"D5 {ind} {campo}", fmt, f"{kc}\nRETURN {RES(campo, Q(ind), 'a', 'c')}")
    medida(F, "D5 3.7 miles", "#,0", "DIVIDE([D5 3.7 A], 1000)")
    medida(F, "D5 3.7 txt", "", "IF(ISBLANK([D5 3.7 A]), \"sin dato\", \"S/ \" & FORMAT([D5 3.7 A], \"#,0\"))")
    medida(F, "D5 Txt 3.6 kpi", "", "\"Agregado \" & FORMAT([D5 3.6 agregado], \"0.0%\") & \" · n = \" & FORMAT([D5 3.6 n] + 0, \"#,0\")")
    medida(F, "D5 Txt 3.7 kpi", "", "\"Mediana · n = \" & FORMAT([D5 3.7 n] + 0, \"#,0\")")
    medida(F, "D5 Subtítulo", "", """
VAR r = [D5 rho A-E]
RETURN "Cobranza mediana: " & FORMAT([D5 Mediana bajo], "0.0%") & " con índice bajo y " & FORMAT([D5 Mediana alto], "0.0%")
    & " con alto; asociación " & IF(ABS(r) < 0.3, "débil", IF(ABS(r) < 0.6, "moderada", "fuerte")) & " (ρ = " & FORMAT(r, "0.00") & ").\"""")
    medida(F, "D5 Meta", "", "\"Dashboard 5 · Analítico · indicadores 3.6, 3.7 y 3.8 · SISMEPRE \" & [D5 Año] & \", SIAF \" & [D5 Año] & \" y RENAMU\"")
    medida(F, "D5 Nota filtro", "", "\"Categorías A a E (\" & [D5 Año] & \") · sin selección = A–E juntas\"")
    medida(F, "D5 Txt terciles", "", """
VAR lo = CALCULATE([D5 Índice máx tercil], Tercil[nivel] = "bajo")
VAR hi = CALCULATE([D5 Índice mín tercil], Tercil[nivel] = "alto")
RETURN "Terciles del índice 3.9: bajo ≤ " & FORMAT(lo, "0.00") & "; alto ≥ " & FORMAT(hi, "0.00") & ".\"""")
    ex = "VAR a = [D5 Año]\n" + extremos(RES("A", Q("3.6"), "a", "k"), tabla="FILTER(ALL('Cat A-G'[categoria]), 'Cat A-G'[categoria] IN {\"A\", \"B\", \"C\", \"D\", \"E\"})")
    medida(F, "D5 Txt 3.6 nota", "", f"""{ex}
RETURN "Mayor: " & cmx & " " & FORMAT(vmx, "0.0%") & "; menor: " & cmn & " " & FORMAT(vmn, "0.0%") & ".\"""")


def escribir_modelo():
    for f in (medidas_d1, medidas_d2, medidas_d3, medidas_d4, medidas_d5, medidas_d6, medidas_ppt):
        f()
    shutil.rmtree(MODELO, ignore_errors=True)
    tablas_dir = os.path.join(MODELO, "definition", "tables")
    os.makedirs(tablas_dir)
    with open(os.path.join(MODELO, "definition.pbism"), "w", encoding="utf-8") as fh:
        json.dump({"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
                   "version": "4.2", "settings": {}}, fh, indent=2)
    escribir(os.path.join(MODELO, "definition", "database.tmdl"), "database\n\tcompatibilityLevel: 1601\n")
    ruta = RAIZ
    escribir(os.path.join(MODELO, "definition", "expressions.tmdl"),
             f'expression RutaProyecto = "{ruta}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
             f'\tlineageTag: {guid("expr", "RutaProyecto")}\n\n'
             f'\tannotation PBI_ResultType = Text\n\n'
             f'\tannotation PBI_NavigationStepName = Navegación\n')
    nombres = []
    # tablas Parquet
    for t in GOLD + AUDIT:
        es_audit = t in AUDIT
        carpeta = os.path.join(RAIZ, "data", "audit" if es_audit else "gold", t)
        cols = esquema(carpeta)
        ls = [f"table {q(t)}", f"\tlineageTag: {guid('t', t)}", ""]
        todas = cols + ([("run_id", "string")] if es_audit else [])
        for c, tipo in todas:
            ls += columna(t, c, tipo, f"sourceColumn: {c}")
        for c, tipo, dax in COL_CALC.get(t, []):
            ls += columna(t, c, tipo, None, dax)
        m = m_parquet(("audit\\" if es_audit else "gold\\") + t, cols, es_audit)
        ls += [f"\tpartition {q(t)} = m", "\t\tmode: import", "\t\tsource ="]
        ls += ["\t\t\t\t" + x for x in m.split("\n")]
        ls += ["", "\tannotation PBI_ResultType = Table", ""]
        escribir(os.path.join(tablas_dir, f"{t}.tmdl"), "\n".join(ls))
        nombres.append(t)
    # tablas calculadas
    for t, (dax, cols) in TABLAS_CALC.items():
        ls = [f"table {q(t)}", f"\tlineageTag: {guid('t', t)}", ""]
        if t == "_Medidas":
            for carpeta, nom, fmt, expr in MEDIDAS:
                ls += medida_tmdl(nom, fmt, expr, carpeta)
        for c, tipo, oculto in cols:
            ls += columna(t, c, tipo, f"sourceColumn: [{c}]", oculto=oculto, calc_tabla=True)
        ls += [f"\tpartition {q(t)} = calculated", "\t\tmode: import", "\t\tsource ="]
        ls += ["\t\t\t\t" + x for x in dax.split("\n")]
        ls += ["", "\tannotation PBI_Id = " + guid("pbi", t).replace("-", ""), ""]
        escribir(os.path.join(tablas_dir, f"{t}.tmdl"), "\n".join(ls))
        nombres.append(t)
    rel = []
    for a, ca, b, cb in RELACIONES:
        rel += [f"relationship {guid('rel', a, ca, b, cb)}", f"\tfromColumn: {q(a)}.{q(ca)}", f"\ttoColumn: {q(b)}.{q(cb)}", ""]
    escribir(os.path.join(MODELO, "definition", "relationships.tmdl"), "\n".join(rel))
    modelo = ["model Model", "\tculture: es-ES", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
              "\tsourceQueryCulture: es-ES", "\tdataAccessOptions", "\t\tlegacyRedirects", "\t\treturnErrorValuesAsNull", "",
              "annotation __PBI_TimeIntelligenceEnabled = 0", "",
              "annotation PBI_QueryOrder = " + json.dumps(["RutaProyecto"] + GOLD + AUDIT, ensure_ascii=False), ""]
    modelo += [f"ref table {q(n)}" for n in nombres]
    escribir(os.path.join(MODELO, "definition", "model.tmdl"), "\n".join(modelo) + "\n")
    print(f"modelo: {len(nombres)} tablas, {len(MEDIDAS)} medidas")


def columna(t, c, tipo, fuente, dax=None, oculto=False, calc_tabla=False):
    ls = [f"\tcolumn {q(c)}" + (f" = {dax}" if dax else ""), f"\t\tdataType: {tipo}"]
    if oculto:
        ls.append("\t\tisHidden")
    fmt = FORMATO_COL.get((t, c))
    if fmt:
        ls.append(f"\t\tformatString: {fmt}")
    ls += [f"\t\tlineageTag: {guid('c', t, c)}", "\t\tsummarizeBy: none"]
    if calc_tabla:
        ls.append("\t\tisNameInferred")
    if fuente:
        ls.append(f"\t\t{fuente}")
    orden = ORDENAR_POR.get((t, c))
    if orden:
        ls.append(f"\t\tsortByColumn: {q(orden)}")
    ls += ["", "\t\tannotation SummarizationSetBy = User", ""]
    return ls


def medida_tmdl(nombre, fmt, expr, carpeta):
    ls = [f"\tmeasure {q(nombre)} ="] + ["\t\t\t" + x for x in expr.split("\n")]
    if fmt and fmt != "@dinamico":
        ls.append(f"\t\tformatString: {fmt}")
    ls += [f"\t\tdisplayFolder: {carpeta}", f"\t\tlineageTag: {guid('m', nombre)}"]
    if fmt == "@dinamico":   # formato según el indicador elegido (en TMDL va al final de la medida)
        ls += ["", "\t\tformatStringDefinition = IF([D5 Indicador] = \"3.6\", \"0.0%\", \"\"\"S/ \"\"#,0\")"]
    ls.append("")
    return ls


def escribir(ruta, texto):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(texto)


if __name__ == "__main__":
    import sys
    escribir_modelo()
    if "--solo-modelo" not in sys.argv:
        import reporte_powerbi
        reporte_powerbi.escribir_reporte(NOMBRES_MEDIDAS)
