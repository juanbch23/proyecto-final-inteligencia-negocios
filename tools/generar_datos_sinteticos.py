#!/usr/bin/env python
"""Genera datos SINTÉTICOS con la misma forma que SIAF, RENAMU y SISMEPRE (para probar el pipeline).
    python tools/generar_datos_sinteticos.py --out /tmp/raw_demo
No sirven para análisis: solo para verificar que el código corre y que las reglas se aplican."""
import argparse
import csv
import random
from pathlib import Path

random.seed(7)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=120, help="municipalidades")
    a = ap.parse_args()
    out = Path(a.out)
    (out / "dataSIAF").mkdir(parents=True, exist_ok=True)
    (out / "dataREANMU").mkdir(exist_ok=True)
    (out / "dataSISMEPRE").mkdir(exist_ok=True)

    cats = "ABCDEFG"
    munis = []
    for i in range(a.n):
        dep, prov, dist = random.randint(1, 25), random.randint(1, 9), random.randint(1, 20)
        prov_flag = i < 25
        cat = random.choice("AB") if prov_flag else random.choice("CDEFGEFG")
        munis.append({"sec": str(300000 + i), "dep": dep, "prov": prov, "dist": 1 if prov_flag else dist,
                      "ubigeo": f"{dep:02d}{prov:02d}{(1 if prov_flag else dist):02d}", "tipo": 1 if prov_flag else 2,
                      "cat": cat, "nombre": f"MUNICIPALIDAD {i}"})
    seen, uniq = set(), []
    for m in munis:
        if m["ubigeo"] not in seen:
            seen.add(m["ubigeo"]); uniq.append(m)
    munis = uniq

    # ------------------------------------------------------------------ SIAF
    cab = ["ANO_DOC", "MES_DOC", "NIVEL_GOBIERNO", "NIVEL_GOBIERNO_NOMBRE", "SECTOR", "SEC_EJEC", "EJECUTORA", "EJECUTORA_NOMBRE",
           "DEPARTAMENTO_EJECUTORA", "PROVINCIA_EJECUTORA", "DISTRITO_EJECUTORA", "FUENTE_FINANCIAMIENTO", "GENERICA",
           "GENERICA_NOMBRE", "SUBGENERICA_NOMBRE", "SUBGENERICA_DET_NOMBRE", "ESPECIFICA_NOMBRE", "ESPECIFICA_DET_NOMBRE",
           "MONTO_PIA", "MONTO_PIM", "MONTO_RECAUDADO"]

    def filas_siaf(anio, meses, coma=False):
        for m in munis:
            for mes in meses:
                for gen, clasif in (("1", "IMPUESTOS - PREDIAL"), ("1", "IMPUESTOS - ALCABALA"), ("3", "TASAS"), ("5", "TRANSFERENCIAS"), ("09", "SALDOS DE BALANCE")):
                    pim = round(random.uniform(1e4, 5e5) * (1 + "ABCDEFG".index(m["cat"]) * -0.1 + 1), 2)
                    rec = round(pim * random.uniform(0.6, 1.3), 2)
                    if random.random() < 0.01:
                        rec = -abs(rec)
                    pia = round(pim * 0.7, 2)
                    f = lambda x: (str(x).replace(".", ",") if coma else str(x))  # noqa: E731
                    yield [anio, mes, "M", "GOBIERNOS LOCALES", "99", m["sec"], "1", m["nombre"],
                           m["dep"] if random.random() < .5 else f"{m['dep']:02d}", m["prov"], m["dist"],
                           "RDR", gen, "G", clasif.split(" - ")[0], "SUB", clasif, "ESP", f(pia), f(pim), f(rec)]
        # entidades que deben excluirse
        for mes in meses:
            yield [anio, mes, "M", "GOBIERNOS LOCALES", "99", "399001", "1", "MANCOMUNIDAD MUNICIPAL X", "15", "1", "1", "RDR", "1", "G", "S", "S", "PREDIAL", "E", "100", "100", "50"]
            yield [anio, mes, "E", "GOBIERNO NACIONAL", "01", "000001", "1", "MINISTERIO", "15", "1", "1", "RDR", "1", "G", "S", "S", "X", "E", "100", "100", "50"]

    def escribir(nombre, filas, sep=",", enc="utf-8"):
        with open(out / "dataSIAF" / nombre, "w", newline="", encoding=enc) as f:
            w = csv.writer(f, delimiter=sep); w.writerow(cab)
            for r in filas:
                w.writerow(r)

    for anio in range(2020, 2025):
        escribir(f"{anio}-Ingreso.csv", filas_siaf(anio, range(1, 13), coma=(anio == 2021)))
    escribir("2025-Ingreso-Mensual.csv", filas_siaf(2025, range(1, 13)))
    escribir("2025-Ingreso-Diario.csv", filas_siaf(2025, range(1, 13)))
    escribir("2026-Ingreso-Mensual.csv", filas_siaf(2026, range(1, 10)))
    escribir("2026-Ingreso-Diario.csv", filas_siaf(2026, range(1, 12)))

    # ------------------------------------------------------------------ RENAMU
    cols = ["Ubigeo", "idmunici", "Tipomuni", "C96", "C96_1", "C96_1_1", "C96_1_1_1", "C96_2", "C96_3", "C96_4", "C96_4_1", "C96_4_2",
            "C97", "C97_1", "C97_1_1", "C97_1_3", "C97_2", "C97_2_2_3", "C97_3", "P16_4", "P16_5", "P17_7", "P31_3", "P32", "P32_1_T", "P33A"] \
           + [f"C97_2_2_3_{k}" for k in range(1, 12)] + [f"X{k}" for k in range(40)]
    with open(out / "dataREANMU" / "Base_RENAMU_2022_f.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";"); w.writerow(cols)
        for m in munis:
            escala = 10 ** (7 - "ABCDEFG".index(m["cat"]) * 0.4)
            c1, c2, c3, c41, c42 = (random.uniform(.05, .6) * escala, random.uniform(0, .01) * escala, random.uniform(.3, 1) * escala, random.uniform(0, .1) * escala, random.uniform(0, .2) * escala)
            c1_1 = c1 * random.uniform(.1, .5)
            c96 = c1 + c2 + c3 + c41 + c42
            g11, g13, g2, g3 = (random.uniform(.05, .3) * c96, random.uniform(.1, .3) * c96, random.uniform(.3, .6) * c96, random.uniform(0, .05) * c96)
            g1 = g11 + g13 + random.uniform(0, .1) * c96
            c97 = g1 + g2 + g3
            obras = g2 * .8
            partes = [random.random() for _ in range(11)]
            partes = [obras * p / sum(partes) for p in partes]
            fm = lambda x: f"{x:.2f}".replace(".", ",")  # noqa: E731
            fila = [m["ubigeo"], m["ubigeo"], m["tipo"], fm(c96), fm(c1), fm(c1_1), fm(c1_1 * .6), fm(c2), fm(c3), fm(c41 + c42), fm(c41), fm(c42),
                    fm(c97), fm(g1), fm(g11), fm(g13), fm(g2), fm(obras), fm(g3), 4, random.choice([5, 1, 2]), random.choice([7, 1, 2]),
                    random.choice([3, 1, 0]), random.choice([1, 2]), random.randint(0, 12) if random.random() > .05 else 714, random.choice([1, 2, 0, " "])]
            fila += [fm(p) for p in partes] + [" " if random.random() < .33 else "1" for _ in range(40)]
            w.writerow(fila)
    # un ubigeo con Tipomuni 3 (se excluye) y otro sin dato
        w.writerow(["999999", "999999", 3] + [" "] * (len(cols) - 3))

    # ------------------------------------------------------------------ SISMEPRE
    sd = out / "dataSISMEPRE"
    forms = [(2022, 1, 6, "3A", "Emisión inicial"), (2022, 1, 7, "3B", "Recaudación"), (2022, 1, 8, "3C", "Saldos"), (2026, 1, 7, "3A", "Emisión inicial"),
             (2026, 1, 8, "3B", "Recaudación"), (2022, 1, 20, "4A", "Arbitrios")]
    with open(sd / "rentas_formulario.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(["ANO_APLICACION", "PERIODO", "FORMULARIO_ID", "TITULO", "ABREVIATURA"])
        w.writerows([(a, p, i, t, ab) for a, p, i, ab, t in forms])
    with open(sd / "rentas_entidad_estado.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(["SEC_EJEC", "ANO_APLICACION", "PERIODO", "ESTADO", "TIPO_META", "CLASIFICACION", "CORREO"])
        for m in munis:
            if random.random() < .9:
                w.writerow([m["sec"], 2018, 1, "A", 2, "C", "a@b.pe"]); w.writerow([m["sec"], 2022, 1, "A", 2, m["cat"], "a@b.pe"])
                w.writerow([m["sec"], 2026, 1, "A", 2, m["cat"], "a@b.pe"])
    with open(sd / "rentas_esat_estadistica_atm.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["SEC_EJEC", "UBIGEO", "ANO_APLICACION", "PERIODO", "FORMULARIO_ID", "ANO_ESTADISTICA", "MES_ESTADISTICA",
                    "MON_EMISIONPREDIAL_AFECTO", "MON_RECAUDACTUAL_ORDIN", "MON_RECAUDACTUAL_COAC", "MON_RECAUDANTER_ORDI", "MON_RECAUDANTER_COAC"])
        for m in munis:
            if m["cat"] in "FG" and random.random() < .7:
                continue
            for anio in range(2020, 2027):
                emi = random.uniform(1e4, 3e6)
                w.writerow([m["sec"], m["ubigeo"], 2022 if anio < 2026 else 2026, 1, 6 if anio < 2026 else 7, anio, 13, round(emi, 2), 0, 0, 0, 0])
                rec = emi * random.uniform(.2, 1.0)
                fid = 7 if anio < 2026 else 8
                if anio % 2 == 0:
                    w.writerow([m["sec"], m["ubigeo"], 2022 if anio < 2026 else 2026, 1, fid, anio, 13, 0, round(rec, 2), round(rec * .05, 2), round(rec * .1, 2), round(rec * .02, 2)])
                else:  # sin mes 13: 12 meses completos
                    for mes in range(1, 13):
                        w.writerow([m["sec"], m["ubigeo"], 2022 if anio < 2026 else 2026, 1, fid, anio, mes, 0, round(rec / 12, 2), 0, round(rec / 120, 2), 0])
                w.writerow([m["sec"], m["ubigeo"], 2022, 1, 6, anio, 5, 0, 0, 0, 0, 0])  # fila todo cero
    with open(sd / "rentas_preguntas.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(["ANO_APLICACION", "PERIODO", "FORMULARIO_ID", "PREGUNTA_ID", "TIPO_CUESTIONARIO_ID", "DESCRIPCION", "CORREO"])
        for pid in (12, 21, 22, 39, 40, 41, 42, 43, 44, 80):
            w.writerow([2022, 1, 9, pid, 4, f"<p>¿Pregunta {pid}?\nlínea 2</p>", ""])
    with open(sd / "rentas_respuestas.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow(["ANO_APLICACION", "PERIODO", "FORMULARIO_ID", "PREGUNTA_ID", "SEC_EJEC", "RESPUESTA_TEXTO"])
        for m in munis:
            if random.random() < .5:
                for pid in (12, 21, 22, 39, 40, 41, 42, 43, 44, 80):
                    if random.random() < .95:
                        w.writerow([2022, 1, 9, pid, m["sec"], random.choice("SN")])
        f.write("2022,1,9,12\n")  # fila mal formada
    print("datos sintéticos en", out, "| municipalidades:", len(munis))


if __name__ == "__main__":
    main()
