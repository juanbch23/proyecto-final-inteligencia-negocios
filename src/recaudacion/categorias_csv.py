"""Emparejamiento del CSV de categorías del profesor con las municipalidades del SIAF.

El CSV solo trae NOMBRE + CATEGORÍA (sin código). Los problemas que resuelve:
  - formato abreviado "M. D." / "M. P." frente a "MUNICIPALIDAD DISTRITAL / PROVINCIAL DE"
  - abreviaturas (STGO., STO., STA., MRC., TNT., CNEL.), tildes, espacios, puntos, paréntesis
  - provinciales con la capital agregada ("CAÑETE - SAN VICENTE")
  - números en cifras ("27 NOVIEMBRE" = "VEINTISIETE DE NOVIEMBRE")
  - homónimos (SANTA ROSA x10): se resuelven por POSICIÓN, porque el archivo está
    armado en bloques ordenados por ubigeo: el candidato correcto es el que queda
    entre el ubigeo de la fila anterior y el de la siguiente.
"""
import re
import unicodedata
from collections import defaultdict

ABREVIATURAS = {
    r"\bSTGO\.": "SANTIAGO", r"\bSTO\.": "SANTO", r"\bSTA\.": "SANTA", r"\bMRC\.": "MARISCAL",
    r"\bMCAL\.": "MARISCAL", r"\bTNT\.": "TENIENTE", r"\bTTE\.": "TENIENTE", r"\bCNEL\.": "CORONEL",
    r"\bGRAL\.": "GENERAL", r"\bPDTE\.": "PRESIDENTE", r"\bSGTO\.": "SARGENTO", r"\bCAP\.": "CAPITAN",
}
NUMEROS = {"27": "VEINTISIETE", "26": "VEINTISEIS", "28": "VEINTIOCHO", "2": "DOS", "3": "TRES"}
PALABRAS_VACIAS = {"DE", "DEL", "LA", "LAS", "LOS", "EL", "Y"}


def normalizar_nombre(nombre):
    """Lleva un nombre del CSV o del SIAF a una forma comparable."""
    s = nombre.upper().replace("¥", "Ñ")                  # el SIAF trae "ORDO¥EZ" (error de codificación)
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")          # quita tildes (Ñ -> N)
    for patron, reemplazo in ABREVIATURAS.items():
        s = re.sub(patron, reemplazo + " ", s)
    s = re.sub(r"^MUNICIPALIDAD (DISTRITAL|METROPOLITANA)", "M. D.", s)
    s = re.sub(r"^MUNICIPALIDAD PROVINCIAL", "M. P.", s)
    s = re.sub(r"^M\s*\.\s*([DP])\s*\.", r"M. \1.", s)                     # "M.P." / "M. D ."
    tipo = s[:5]
    if tipo == "M. P.":
        s = re.sub(r"\s*-.*$", "", s)                                        # quita "- CAPITAL"
    s = re.sub(r"\(.*?\)", " ", s[5:])                                       # quita "(CERCADO)"
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    palabras = [NUMEROS.get(p, p) for p in s.split() if p not in PALABRAS_VACIAS]
    return tipo + " " + " ".join(palabras)


def emparejar(filas_csv, municipalidades):
    """filas_csv: lista de (nombre_csv, categoria) EN EL ORDEN DEL ARCHIVO (el orden importa: pasada 3).
    municipalidades: lista de (sec_ejec, nombre_siaf, ubigeo).
    Devuelve: dict sec_ejec -> (categoria, metodo) y estadísticas del emparejamiento."""
    filas = [(n, (c or "").strip().upper()) for n, c in filas_csv if n]

    por_nombre = defaultdict(list)
    ubigeo_de = {}
    for sec, nombre, ubigeo in municipalidades:
        por_nombre[normalizar_nombre(nombre)].append(sec)
        ubigeo_de[sec] = int(ubigeo)

    normalizados = [normalizar_nombre(n) for n, _ in filas]

    # Pasada 1: nombre normalizado idéntico
    candidatos = [por_nombre.get(n, []) for n in normalizados]
    metodo_base = ["nombre_exacto" if c else None for c in candidatos]

    # Pasada 2: nombre truncado o abreviado en el CSV ("ABELARDO PARDO" ⊂ "ABELARDO PARDO LEZAMETA"):
    # mismo tipo (M. D. / M. P.) y todas las palabras de uno contenidas en el otro.
    palabras_siaf = [(clave[:5], set(clave[6:].split()), secs) for clave, secs in por_nombre.items()]
    for i, n in enumerate(normalizados):
        if candidatos[i]:
            continue
        tipo, pal = n[:5], set(n[6:].split())
        parciales = [s for t, p, secs in palabras_siaf if t == tipo and pal and (pal <= p or p <= pal)
                     for s in secs]
        if parciales:
            candidatos[i], metodo_base[i] = parciales, "nombre_parcial"

    asignado = [c[0] if len(c) == 1 else None for c in candidatos]
    metodo = [metodo_base[i] if asignado[i] else None for i in range(len(filas))]

    # Pasada 3 (se repite mientras resuelva algo): homónimos por POSICIÓN. Se elige el candidato
    # cuyo ubigeo queda entre el de la fila emparejada anterior y el de la siguiente.
    cambio = True
    while cambio:
        cambio = False
        for i, cands in enumerate(candidatos):
            if asignado[i] or len(cands) < 2:
                continue
            previo = next((ubigeo_de[asignado[j]] for j in range(i - 1, -1, -1) if asignado[j]), 0)
            siguiente = next((ubigeo_de[asignado[j]] for j in range(i + 1, len(filas)) if asignado[j]), 999999)
            dentro = [s for s in cands if previo < ubigeo_de[s] < siguiente] if previo < siguiente else []
            if len(dentro) == 1:
                asignado[i], metodo[i], cambio = dentro[0], metodo_base[i] + "+posicion", True

    resultado, usados_dos_veces = {}, set()
    for (nombre, cat), sec, met in zip(filas, asignado, metodo):
        if not sec:
            continue
        if sec in resultado:                                  # dos filas apuntan a la misma: se descarta
            usados_dos_veces.add(sec)
            continue
        resultado[sec] = (cat, met)
    for sec in usados_dos_veces:
        resultado.pop(sec, None)

    estadisticas = {
        "filas_csv": len(filas),
        **{f"emparejadas_{m}": sum(1 for v in resultado.values() if v[1] == m)
           for m in ("nombre_exacto", "nombre_parcial", "nombre_exacto+posicion", "nombre_parcial+posicion")},
        "sin_emparejar": sum(1 for a in asignado if not a),
        "descartadas_conflicto": sum(1 for a in asignado if a in usados_dos_veces),
        "nombres_sin_pareja": [n for (n, _), a in zip(filas, asignado) if not a][:30],
    }
    return resultado, estadisticas
