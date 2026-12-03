"""Capa GOLD: indicadores 3.1 a 3.9, metas A/C/P, semáforo y marts para los 6 dashboards.

Método (documento de indicadores, sección 3):
  A = mediana de la categoría | P = percentil 75 (25 si menor es mejor) | C = A + 0,5 x (P - A)
  (3.1 usa meta fija de 100 % del PIM) | latencia = (C - A) / C | semáforo por municipalidad:
  verde si latencia <= 0, ámbar si <= 10 %, rojo si mayor.
"""
from __future__ import annotations

import os

import pandas as pd
from pyspark.sql import Window
from pyspark.sql import functions as F

from . import config
from .audit import Auditor
from .spark_utils import guardar

CATS = config.CATEGORIAS
ETIQUETAS_PRACTICAS = {
    "usa_srtm": "Usa el SRTM (registro tributario)", "tiene_sist_renta": "Sistema de renta y administración tributaria",
    "personal_exclusivo": "Personal exclusivo en tributos", "area_coactiva": "Área de ejecución coactiva",
    "pago_linea": "Pago en línea por la web",
    "uso_catastro": "Uso del catastro", "indicador_morosidad": "Indicador de morosidad",
    "proc_registro_predios": "Procedimiento: registro de predios",
    "proc_registro_contribuyentes": "Procedimiento: registro de contribuyentes",
    "proc_declaracion_jurada": "Procedimiento: declaración jurada",
    "proc_calculo_deuda": "Procedimiento: cálculo de la deuda",
    "proc_fiscalizacion": "Procedimiento: fiscalización", "fraccionamiento": "Fraccionamiento de deuda",
    "estrategia_cobranza": "Estrategia de cobranza",
}
OBRAS = {1: "Educación", 2: "Salud", 3: "Sociales y culturales", 4: "Agua y saneamiento", 5: "Agrícola",
         6: "Eléctrica", 7: "Vial", 8: "Parques", 9: "Administrativos", 10: "Otras estructuras", 11: "Otras obras"}
COLS_LARGO = ["indicador_id", "anio", "ubigeo", "sec_ejec", "categoria", "tipo_muni", "valor", "numerador",
              "denominador", "valido", "motivo_exclusion"]


def _pos(c: str):
    """col > 0, con NULL tratado como falso (para que los motivos de exclusión no queden en NULL)."""
    return F.coalesce(F.col(c) > 0, F.lit(False))


def _pct(col: str, p: float):
    return F.expr(f"percentile({col}, {p})")


def _leer(spark, capa: str, *p):
    return spark.read.parquet(config.ruta(capa, *p))


def _existe(capa: str, *p) -> bool:
    return os.path.exists(config.ruta(capa, *p))


# ============================================================================= helpers de enriquecimiento
def _enriquecer(df, dim, ent):
    """Agrega categoria y tipo_muni. Categoría: por entidad (SEC_EJEC) y, si falta, por ubigeo."""
    d = (df.join(ent.select("sec_ejec", F.col("categoria").alias("_cat_ent")), "sec_ejec", "left")
         .join(dim.select("ubigeo", F.col("categoria").alias("_cat_dim"), "tipo_muni"), "ubigeo", "left"))
    return (d.withColumn("categoria", F.coalesce("_cat_ent", "_cat_dim", F.lit("SIN")))
            .withColumn("tipo_muni", F.coalesce("tipo_muni", F.lit("Sin dato"))).drop("_cat_ent", "_cat_dim"))


def _std(df, ind: str, anio, num=None, den=None, valor=None, valido=None, motivo=None):
    v = valor if valor is not None else F.when(den > 0, num / den)
    ok = F.coalesce(valido if valido is not None else v.isNotNull(), F.lit(False))
    return df.select(
        F.lit(ind).alias("indicador_id"), anio.cast("int").alias("anio"), "ubigeo", "sec_ejec", "categoria", "tipo_muni",
        v.alias("valor"), (num if num is not None else F.lit(None).cast("double")).alias("numerador"),
        (den if den is not None else F.lit(None).cast("double")).alias("denominador"),
        ok.alias("valido"),
        F.when(ok, F.lit(None).cast("string")).otherwise(motivo if motivo is not None else F.lit("sin_dato")).alias("motivo_exclusion"))


# ============================================================================= dimensiones
def gold_dimensiones(spark, aud: Auditor):
    with aud.etapa("gold", "gold/dimensiones") as e:
        dim = _leer(spark, "silver", "dim_municipalidad").drop("_run_id", "_proc_ts")
        e["filas_in"] = e["filas_out"] = guardar(dim, config.ruta("gold", "dim_municipalidad"), aud.run_id, coalesce=1)

        filas = [(k, i + 1, f"Categoría {k}", "Provincial" if k in ("A", "B") else "Distrital") for i, k in enumerate(CATS)]
        filas.append(("SIN", 8, "Sin categoría", "Sin dato"))
        guardar(spark.createDataFrame(filas, ["categoria", "orden", "descripcion", "tipo_predominante"]),
                config.ruta("gold", "dim_categoria"), aud.run_id, coalesce=1)

        filas_ind = [(i["id"], i["nombre"], i["tipo"], i["fuente"], i["direccion"], i["meta"], i.get("meta_fija"),
                      i["formato"], i["anio_modo"], i.get("anio_ref"), i["formula"]) for i in config.REGLAS["indicadores"]]
        guardar(spark.createDataFrame(filas_ind, "indicador_id string, nombre string, tipo string, fuente string, "
                                      "direccion string, meta string, meta_fija double, formato string, anio_modo string, "
                                      "anio_ref int, formula string"),
                config.ruta("gold", "dim_indicador"), aud.run_id, coalesce=1)

        fact = _leer(spark, "silver", "siaf_ingreso_anual")
        a = fact.groupBy("anio").agg(F.max("anio_parcial").alias("es_parcial"), F.max("mes_max").alias("mes_max_siaf"),
                                     F.first("granularidad_fuente").alias("fuente_siaf"))
        guardar(a, config.ruta("gold", "dim_anio"), aud.run_id, coalesce=1)


# ============================================================================= SIAF
def gold_siaf(spark, aud: Auditor):
    fin = config.SIAF["geneticas_financiamiento"]
    with aud.etapa("gold", "gold/fact_siaf_muni_anio", fuente="SIAF") as e:
        f = _leer(spark, "silver", "siaf_ingreso_anual")
        dim = _leer(spark, "gold", "dim_municipalidad")
        ent = _leer(spark, "silver", "puente_entidad").select("sec_ejec", "categoria").dropDuplicates(["sec_ejec"])
        esfin = F.col("generica").isin(*fin)
        g = f.groupBy("anio", "sec_ejec", "ubigeo").agg(
            F.max("ejecutora_nombre").alias("ejecutora_nombre"),
            F.sum("pia").alias("pia"), F.sum("pim").alias("pim"), F.sum("recaudado").alias("recaudado"),
            F.sum(F.when(~esfin, F.col("pia"))).alias("pia_sf"), F.sum(F.when(~esfin, F.col("pim"))).alias("pim_sf"),
            F.sum(F.when(~esfin, F.col("recaudado"))).alias("recaudado_sf"),
            F.sum(F.when(F.col("es_predial") & ~esfin, F.col("recaudado"))).alias("recaudado_predial_siaf"),
            F.max("anio_parcial").alias("anio_parcial"), F.max("mes_max").alias("mes_max"))
        for c in ("pia", "pim", "recaudado", "pia_sf", "pim_sf", "recaudado_sf", "recaudado_predial_siaf"):
            g = g.withColumn(c, F.round(c, 2))          # céntimos: comparaciones exactas (recaudado >= PIM)
        g = _enriquecer(g, dim, ent)
        e["filas_in"] = f.count()
        e["filas_out"] = guardar(g, config.ruta("gold", "fact_siaf_muni_anio"), aud.run_id, coalesce=1)

    with aud.etapa("gold", "gold/mart_siaf_serie", fuente="SIAF") as e:
        s = _leer(spark, "gold", "fact_siaf_muni_anio")
        m = s.groupBy("anio", "categoria", "tipo_muni").agg(
            F.countDistinct("sec_ejec").alias("n_entidades"),
            *[F.sum(c).alias(c) for c in ("pia", "pim", "recaudado", "pia_sf", "pim_sf", "recaudado_sf", "recaudado_predial_siaf")],
            F.max("anio_parcial").alias("anio_parcial"))
        e["filas_out"] = guardar(m, config.ruta("gold", "mart_siaf_serie"), aud.run_id, coalesce=1)


# ============================================================================= Capacidad (3.9)
def gold_capacidad(spark, aud: Auditor):
    cq = config.CUESTIONARIO
    with aud.etapa("gold", "gold/fact_capacidad_muni", fuente="RENAMU+SISMEPRE") as e:
        ren = _leer(spark, "silver", "renamu_perfil").select(
            "ubigeo", "usa_srtm", "tiene_sist_renta", "personal_exclusivo", "area_coactiva", "pago_linea", "sub_renamu")
        dim = _leer(spark, "gold", "dim_municipalidad").select("ubigeo", "sec_ejec", "categoria", "tipo_muni")
        puente = _leer(spark, "silver", "puente_entidad").select("sec_ejec", "ubigeo").filter("ubigeo is not null")
        q = _leer(spark, "silver", "sismepre_cuestionario")
        qe = q.groupBy("sec_ejec").agg(F.count("*").alias("n_resp_sis"), F.sum("es_si").alias("n_si_sis")) \
              .withColumn("sub_sismepre", F.when(F.col("n_resp_sis") >= cq["min_respondidas"], F.col("n_si_sis") / F.col("n_resp_sis")))
        qu = qe.join(puente, "sec_ejec", "left").groupBy("ubigeo").agg(
            F.max("n_resp_sis").alias("n_resp_sis"), F.max("n_si_sis").alias("n_si_sis"), F.max("sub_sismepre").alias("sub_sismepre"))
        cap = ren.join(dim, "ubigeo", "left").join(qu, "ubigeo", "left")
        t = config.UMBRALES
        cap = (cap.withColumn("categoria", F.coalesce("categoria", F.lit("SIN")))
               .withColumn("tipo_muni", F.coalesce("tipo_muni", F.lit("Sin dato")))
               .withColumn("indice", F.when(F.col("sub_sismepre").isNotNull(), (F.col("sub_renamu") + F.col("sub_sismepre")) / 2)
                           .otherwise(F.col("sub_renamu")))
               .withColumn("tiene_cuestionario", F.col("sub_sismepre").isNotNull())
               .withColumn("nivel", F.when(F.col("indice") <= t["nivel_capacidad_bajo_hasta"], "bajo")
                           .when(F.col("indice") <= t["nivel_capacidad_medio_hasta"], "medio").otherwise("alto")))
        e["filas_out"] = guardar(cap, config.ruta("gold", "fact_capacidad_muni"), aud.run_id, coalesce=1)

    with aud.etapa("gold", "gold/mart_practicas_capacidad", fuente="RENAMU+SISMEPRE") as e:
        cap = _leer(spark, "gold", "fact_capacidad_muni")
        piezas = []
        for p in ("usa_srtm", "tiene_sist_renta", "personal_exclusivo", "area_coactiva", "pago_linea"):
            piezas.append(cap.select(F.lit("RENAMU").alias("fuente"), F.lit(p).alias("practica"), "categoria", "tipo_muni",
                                     F.col(p).cast("double").alias("si")))
        ent = _leer(spark, "silver", "puente_entidad").select("sec_ejec", "categoria").dropDuplicates(["sec_ejec"])
        dim = _leer(spark, "gold", "dim_municipalidad").select("ubigeo", "tipo_muni")
        pe = _leer(spark, "silver", "puente_entidad").select("sec_ejec", "ubigeo").dropDuplicates(["sec_ejec"])
        q = (_leer(spark, "silver", "sismepre_cuestionario").join(ent, "sec_ejec", "left").join(pe, "sec_ejec", "left")
             .join(dim, "ubigeo", "left"))
        piezas.append(q.select(F.lit("SISMEPRE").alias("fuente"), "practica", F.coalesce("categoria", F.lit("SIN")).alias("categoria"),
                               F.coalesce("tipo_muni", F.lit("Sin dato")).alias("tipo_muni"), F.col("es_si").cast("double").alias("si")))
        u = piezas[0]
        for x in piezas[1:]:
            u = u.unionByName(x)
        por_cat = u.groupBy("fuente", "practica", "categoria").agg(F.count("*").alias("n"), F.sum("si").alias("n_si")) \
                   .withColumn("tipo_muni", F.lit("Todos"))
        tot = u.filter(F.col("categoria").isin(*CATS))
        por_tot = tot.groupBy("fuente", "practica").agg(F.count("*").alias("n"), F.sum("si").alias("n_si")) \
                     .withColumn("categoria", F.lit("TOTAL")).withColumn("tipo_muni", F.lit("Todos"))
        por_tipo = tot.groupBy("fuente", "practica", "tipo_muni").agg(F.count("*").alias("n"), F.sum("si").alias("n_si")) \
                      .withColumn("categoria", F.lit("TOTAL"))
        r = por_cat.unionByName(por_tot).unionByName(por_tipo.select(*por_cat.columns))
        r = r.withColumn("pct_si", F.col("n_si") / F.col("n"))
        etiq = spark.createDataFrame(list(ETIQUETAS_PRACTICAS.items()), ["practica", "etiqueta"])
        r = r.join(etiq, "practica", "left")
        e["filas_out"] = guardar(r, config.ruta("gold", "mart_practicas_capacidad"), aud.run_id, coalesce=1)


# ============================================================================= Indicadores (largo)
def _construir_largo(spark, aud: Auditor):
    u = config.UMBRALES
    ren = _leer(spark, "silver", "renamu_perfil")
    dim = _leer(spark, "gold", "dim_municipalidad")
    ent = _leer(spark, "silver", "puente_entidad")
    ent_cat = ent.select("sec_ejec", "categoria").dropDuplicates(["sec_ejec"])
    ent_ubi = ent.select("sec_ejec", F.col("ubigeo").alias("ubigeo_puente")).filter("ubigeo_puente is not null").dropDuplicates(["sec_ejec"])
    piezas = []

    # --- 3.1 / 3.1b  (SIAF, serie por año)
    s = _leer(spark, "gold", "fact_siaf_muni_anio")
    piezas.append(_std(s, "3.1", F.col("anio"), num=F.col("recaudado"), den=F.col("pim"), motivo=F.lit("sin_PIM")))
    piezas.append(_std(s, "3.1b", F.col("anio"), num=F.col("recaudado_sf"), den=F.col("pim_sf"), motivo=F.lit("sin_PIM")))

    # --- RENAMU 2021: 3.2 a 3.4
    anio_fin = F.lit(int(config.RENAMU["anio_finanzas"]))
    rd = ren.join(dim.select("ubigeo", "sec_ejec", "categoria"), "ubigeo", "left") \
            .withColumn("categoria", F.coalesce("categoria", F.lit("SIN")))
    z = lambda k: F.coalesce(F.col(k), F.lit(0.0))  # noqa: E731
    ing_sf = F.col("c96") - z("c96_4")
    for ind, nume, deno, mot in (
        ("3.2", F.col("c96_1"), ing_sf, "ingresos_sin_financiamiento<=0"),
        ("3.2b", F.col("c96_3"), ing_sf, "ingresos_sin_financiamiento<=0"),
        ("3.3", F.col("c97_2"), F.col("c97"), "gasto_total<=0"),
        ("3.3b", F.col("c97_1_1"), F.col("c97"), "gasto_total<=0"),
        ("3.3c", F.col("c97_1"), F.col("c97"), "gasto_total<=0"),
        ("3.3d", F.col("c97_3"), F.col("c97"), "gasto_total<=0"),
        ("3.4", F.col("c96_1"), F.col("c97_1"), "gasto_corriente<=0"),
        ("3.4b", F.col("c96_1_1"), F.col("c97_1_1"), "personal<=0"),
    ):
        piezas.append(_std(rd, ind, anio_fin, num=nume, den=deno, motivo=F.lit(mot)))

    # --- SISMEPRE: 3.5, 3.6, 3.7
    p = _leer(spark, "silver", "sismepre_predial_anual").join(ent_ubi, "sec_ejec", "left") \
        .withColumn("ubigeo", F.coalesce("ubigeo", "ubigeo_puente")).drop("ubigeo_puente")
    p = _enriquecer(p, dim, ent_cat)
    cob = F.col("rec_act_ord") / F.col("emision")
    piezas.append(_std(
        p, "3.5", F.col("anio"), num=F.col("rec_act_ord"), den=F.col("emision"),
        valor=F.when((F.col("emision") > 0) & F.col("rec_act_ord").isNotNull(), cob),
        valido=(F.col("emision") > 0) & F.col("rec_act_ord").isNotNull() & (cob <= u["cobranza_max"]),
        motivo=F.when(~_pos("emision"), "sin_emision").when(F.col("rec_act_ord").isNull(), "sin_recaudacion")
                .otherwise("cobranza_mayor_150pct")))

    sf = s.groupBy("anio", "sec_ejec").agg(F.sum("recaudado_sf").alias("rec_sf_siaf"))
    p36 = p.join(sf, ["anio", "sec_ejec"], "left")
    peso = F.col("predial_total") / F.col("rec_sf_siaf")
    piezas.append(_std(
        p36, "3.6", F.col("anio"), num=F.col("predial_total"), den=F.col("rec_sf_siaf"),
        valor=F.when((F.col("predial_total") > 0) & (F.col("rec_sf_siaf") > 0), peso),
        valido=(F.col("predial_total") > 0) & (F.col("rec_sf_siaf") > 0) & (peso <= u["peso_predial_max"]),
        motivo=F.when(~_pos("predial_total"), "sin_predial").when(~_pos("rec_sf_siaf"), "sin_recaudado_siaf")
                .otherwise("peso_mayor_100pct")))

    r37 = ren.select("ubigeo", "p32", "p32_1_t")
    p37 = p.join(r37, "ubigeo", "left")
    ok37 = ((F.col("p32") == 1) & F.col("p32_1_t").between(u["personal_tributario_min"], u["personal_tributario_max"])
            & (F.col("predial_total") > 0))
    piezas.append(_std(
        p37, "3.7", F.col("anio"), num=F.col("predial_total"), den=F.col("p32_1_t"),
        valor=F.when(ok37, F.col("predial_total") / F.col("p32_1_t")), valido=ok37,
        motivo=F.when(F.col("p32").isNull(), "sin_renamu").when(F.col("p32") != 1, "sin_personal_exclusivo")
                .when(~F.coalesce(F.col("p32_1_t").between(u["personal_tributario_min"], u["personal_tributario_max"]), F.lit(False)), "personal_fuera_de_rango")
                .otherwise("sin_predial")))

    # --- 3.9 (año de gestión RENAMU 2022)
    cap = _leer(spark, "gold", "fact_capacidad_muni")
    anio_g = F.lit(int(config.RENAMU["anio_gestion"]))
    c = cap.select("ubigeo", "sec_ejec", "categoria", "tipo_muni", "sub_renamu", "sub_sismepre", "indice",
                   (F.col("usa_srtm") + F.col("tiene_sist_renta") + F.col("personal_exclusivo") + F.col("area_coactiva") + F.col("pago_linea")).cast("double").alias("n_si_ren"))
    piezas.append(_std(c, "3.9", anio_g, valor=F.col("indice")))
    piezas.append(_std(c, "3.9a", anio_g, num=F.col("n_si_ren"), den=F.lit(5.0), valor=F.col("sub_renamu")))
    q = _leer(spark, "silver", "sismepre_cuestionario").groupBy("sec_ejec").agg(
        F.count("*").alias("n_resp"), F.sum("es_si").cast("double").alias("n_si"))
    q = q.join(ent_ubi.withColumnRenamed("ubigeo_puente", "ubigeo"), "sec_ejec", "left")
    q = _enriquecer(q, dim, ent_cat)
    sub_s = F.col("n_si") / F.col("n_resp")
    piezas.append(_std(q, "3.9b", anio_g, num=F.col("n_si"), den=F.col("n_resp").cast("double"),
                       valor=F.when(F.col("n_resp") >= config.CUESTIONARIO["min_respondidas"], sub_s),
                       motivo=F.lit("menos_de_8_respondidas")))
    out = piezas[0].select(*COLS_LARGO)
    for x in piezas[1:]:
        out = out.unionByName(x.select(*COLS_LARGO))
    return out


def _resumen_y_semaforo(spark, largo, aud: Auditor):
    umb = config.UMBRALES
    ind = spark.read.parquet(config.ruta("gold", "dim_indicador")).select("indicador_id", "direccion", "meta", "meta_fija")
    v = largo.filter("valido and valor is not null").join(F.broadcast(ind), "indicador_id", "left")
    vcat = v.filter(F.col("categoria").isin(*CATS))

    def estad(df, claves):
        return df.groupBy(*claves).agg(
            F.count("*").alias("n"), _pct("valor", 0.5).alias("A"), _pct("valor", 0.1).alias("p10"),
            _pct("valor", 0.25).alias("p25"), _pct("valor", 0.75).alias("p75"), _pct("valor", 0.9).alias("p90"),
            F.sum(F.when(F.col("denominador") > 0, F.col("numerador"))).alias("_sn"),
            F.sum(F.when(F.col("denominador") > 0, F.col("denominador"))).alias("_sd"))

    s_cat = estad(vcat, ["indicador_id", "anio", "categoria"]).withColumn("tipo_muni", F.lit("Todos"))
    s_tot = estad(vcat, ["indicador_id", "anio"]).withColumn("categoria", F.lit("TOTAL")).withColumn("tipo_muni", F.lit("Todos"))
    s_tip = estad(vcat, ["indicador_id", "anio", "tipo_muni"]).withColumn("categoria", F.lit("TOTAL"))
    # rejilla A-G completa (n = 0 cuando no hay datos, p. ej. F y G en 3.5 a 3.7)
    ids = largo.select("indicador_id", "anio").distinct()
    grid = ids.crossJoin(spark.createDataFrame([(k,) for k in CATS], ["categoria"])).withColumn("tipo_muni", F.lit("Todos"))
    s_cat = grid.join(s_cat, ["indicador_id", "anio", "categoria", "tipo_muni"], "left")
    cols = ["indicador_id", "anio", "categoria", "tipo_muni", "n", "A", "p10", "p25", "p75", "p90", "_sn", "_sd"]
    st = s_cat.select(*cols).unionByName(s_tot.select(*cols)).unionByName(s_tip.select(*cols))
    st = st.withColumn("n", F.coalesce("n", F.lit(0))).join(F.broadcast(ind), "indicador_id", "left")

    es_cat = F.col("categoria") != "TOTAL"
    P = F.when(F.col("direccion") == "menor", F.col("p25")).otherwise(F.col("p75"))
    frac = umb["meta_fraccion_distancia"]
    C = (F.when(es_cat & (F.col("meta") == "fija"), F.col("meta_fija"))
          .when(es_cat & (F.col("meta") == "mitad_distancia"), F.col("A") + frac * (P - F.col("A"))))
    st = st.withColumn("P", P).withColumn("C", C).withColumn("agregado", F.when(F.col("_sd") > 0, F.col("_sn") / F.col("_sd"))).drop("_sn", "_sd")
    lat = F.when(F.col("C").isNull() | (F.col("C") == 0), None).when(
        F.col("direccion") == "menor", (F.col("A") - F.col("C")) / F.col("A")).otherwise((F.col("C") - F.col("A")) / F.col("C"))
    pot = F.when(F.col("P").isNull() | (F.col("P") == 0) | (F.col("A").isNull()), None).when(
        F.col("direccion") == "menor", (F.col("A") - F.col("P")) / F.col("A")).otherwise((F.col("P") - F.col("A")) / F.col("P"))
    st = st.withColumn("latencia", lat).withColumn("indice_potencialidad", pot)
    st = st.withColumn("semaforo_cat", F.when(F.col("latencia").isNull(), None).when(F.col("latencia") <= 0, "verde")
                       .when(F.col("latencia") <= umb["semaforo_ambar"], "ambar").otherwise("rojo"))

    # semáforo por municipalidad con la C y P de su categoría
    ref = st.filter(es_cat & F.col("categoria").isin(*CATS)).select(
        "indicador_id", "anio", "categoria", F.col("C").alias("meta_C"), F.col("P").alias("pot_P"), "direccion")
    m = largo.join(ref, ["indicador_id", "anio", "categoria"], "left")
    lat_i = F.when(F.col("meta_C").isNull() | (F.col("meta_C") == 0) | ~F.col("valido") | F.col("valor").isNull(), None).when(
        F.col("direccion") == "menor", (F.col("valor") - F.col("meta_C")) / F.col("valor")).otherwise((F.col("meta_C") - F.col("valor")) / F.col("meta_C"))
    m = m.withColumn("latencia", lat_i).withColumn(
        "indice_potencialidad",
        F.when(F.col("pot_P").isNull() | (F.col("pot_P") == 0) | ~F.col("valido") | F.col("valor").isNull(), None).when(
            F.col("direccion") == "menor", (F.col("valor") - F.col("pot_P")) / F.col("valor")).otherwise((F.col("pot_P") - F.col("valor")) / F.col("pot_P")))
    m = m.withColumn("semaforo", F.when(F.col("latencia").isNull(), None).when(F.col("latencia") <= 0, "verde")
                     .when(F.col("latencia") <= umb["semaforo_ambar"], "ambar").otherwise("rojo")).drop("direccion")

    cnt = m.filter(F.col("semaforo").isNotNull()).groupBy("indicador_id", "anio", "categoria").agg(
        F.sum((F.col("semaforo") == "verde").cast("int")).alias("n_verde"),
        F.sum((F.col("semaforo") == "ambar").cast("int")).alias("n_ambar"),
        F.sum((F.col("semaforo") == "rojo").cast("int")).alias("n_rojo")).withColumn("tipo_muni", F.lit("Todos"))
    st = st.join(cnt, ["indicador_id", "anio", "categoria", "tipo_muni"], "left")
    for c_, p_ in (("verde", "n_verde"), ("ambar", "n_ambar"), ("rojo", "n_rojo")):
        st = st.withColumn(f"pct_{c_}", F.when((F.col("n") > 0) & F.col("C").isNotNull(), F.coalesce(F.col(p_), F.lit(0)) / F.col("n")))
    st = st.drop("direccion", "meta", "meta_fija")
    return st, m


def gold_indicadores(spark, aud: Auditor):
    with aud.etapa("gold", "gold/fact_indicador_muni+resumen") as e:
        largo = _construir_largo(spark, aud).persist()
        try:
            resumen, muni = _resumen_y_semaforo(spark, largo, aud)
            e["filas_in"] = largo.count()
            e["filas_out"] = guardar(muni, config.ruta("gold", "fact_indicador_muni"), aud.run_id, coalesce=1)
            guardar(resumen, config.ruta("gold", "fact_indicador_resumen"), aud.run_id, coalesce=1)
        finally:
            largo.unpersist()
        m = _leer(spark, "gold", "fact_indicador_muni")
        dup = m.groupBy("indicador_id", "anio", "ubigeo", "sec_ejec").count().filter("count > 1").count()
        aud.check("gold", "gold/fact_indicador_muni", "llave_indicador_anio_entidad_unica", observado=dup, esperado=0,
                  tolerancia=0, severidad="error")
        for r in m.groupBy("indicador_id").agg(F.count("*").alias("filas"), F.sum(F.col("valido").cast("int")).alias("validos")).collect():
            aud.check("gold", "gold/fact_indicador_muni", f"indicador_{r['indicador_id']}_filas_validas", observado=r["validos"],
                      detalle=f"{r['validos']} válidas de {r['filas']}", ok=None)
        bad = _leer(spark, "gold", "fact_indicador_resumen").filter(
            (F.col("n") > 0) & F.col("semaforo_cat").isNotNull() & (F.col("categoria") != "TOTAL") & F.col("pct_verde").isNotNull()
            & (F.abs(F.col("pct_verde") + F.col("pct_ambar") + F.col("pct_rojo") - 1) > 1e-9)).count()
        aud.check("gold", "gold/fact_indicador_resumen", "semaforo_suma_100pct", observado=bad, esperado=0, tolerancia=0, severidad="error")


# ============================================================================= Marts de composición (D2) y capacidad (D5)
def gold_marts(spark, aud: Auditor):
    anio_f = int(config.RENAMU["anio_finanzas"])
    with aud.etapa("gold", "gold/mart_composicion", fuente="RENAMU") as e:
        ren = _leer(spark, "silver", "renamu_perfil")
        dim = _leer(spark, "gold", "dim_municipalidad").select("ubigeo", "categoria")
        r = ren.join(dim, "ubigeo", "left").withColumn("categoria", F.coalesce("categoria", F.lit("SIN")))
        have = set(r.columns)
        z = lambda k: F.coalesce(F.col(k), F.lit(0.0)) if k in have else F.lit(0.0)  # noqa: E731

        ingreso = {"Impuestos y contribuciones": z("c96_1_1"), "Otros ingresos corrientes": z("c96_1") - z("c96_1_1"),
                   "Ingresos de capital": z("c96_2"), "Transferencias": z("c96_3"),
                   "Endeudamiento": z("c96_4_1") if "c96_4_1" in have else z("c96_4"),
                   "Saldos de balance": z("c96_4_2")}
        gasto = {"Personal y obligaciones sociales": z("c97_1_1"), "Bienes y servicios": z("c97_1_3"),
                 "Otros gastos corrientes": z("c97_1") - z("c97_1_1") - z("c97_1_3"),
                 "Gasto de capital": z("c97_2"), "Servicio de la deuda": z("c97_3")}

        def componer(comp: dict, total, tipo: str):
            piezas = []
            for nombre, expr in comp.items():
                d = r.select("categoria", "tipo_muni", expr.alias("monto"), total.alias("total"))
                d = d.withColumn("share", F.when(F.col("total") > 0, F.col("monto") / F.col("total")))
                for cat_expr in (None, "TOTAL"):
                    base = d if cat_expr is None else d.filter(F.col("categoria").isin(*CATS)).withColumn("categoria", F.lit(cat_expr))
                    g = base.groupBy("categoria").agg(F.count("*").alias("n"), F.sum("monto").alias("monto_total"),
                                                      F.sum("total").alias("total"), _pct("share", 0.5).alias("pct_mediana"))
                    piezas.append(g.withColumn("componente", F.lit(nombre)).withColumn("tipo", F.lit(tipo)))
            out = piezas[0]
            for x in piezas[1:]:
                out = out.unionByName(x)
            return out.withColumn("pct_agregado", F.when(F.col("total") > 0, F.col("monto_total") / F.col("total"))) \
                      .withColumn("anio", F.lit(anio_f))

        comp = componer(ingreso, z("c96"), "ingreso").unionByName(componer(gasto, z("c97"), "gasto"))
        e["filas_out"] = guardar(comp, config.ruta("gold", "mart_composicion"), aud.run_id, coalesce=1)

        # obras por tipo
        piezas = []
        for k, nombre in OBRAS.items():
            col = f"c97_2_2_3_{k}"
            if col not in have or "c97_2_2_3" not in have:
                continue
            d = r.select("categoria", F.col(col).alias("monto"), F.col("c97_2_2_3").alias("obras"))
            for cat_expr in (None, "TOTAL"):
                base = d if cat_expr is None else d.filter(F.col("categoria").isin(*CATS)).withColumn("categoria", F.lit(cat_expr))
                g = base.groupBy("categoria").agg(F.sum("monto").alias("monto_total"), F.sum("obras").alias("obras_total"), F.count("*").alias("n"))
                piezas.append(g.withColumn("tipo_obra", F.lit(nombre)).withColumn("orden", F.lit(k)))
        if piezas:
            out = piezas[0]
            for x in piezas[1:]:
                out = out.unionByName(x)
            out = out.withColumn("pct", F.when(F.col("obras_total") > 0, F.col("monto_total") / F.col("obras_total"))).withColumn("anio", F.lit(anio_f))
            guardar(out, config.ruta("gold", "mart_obras_tipo"), aud.run_id, coalesce=1)
        else:
            aud.check("gold", "gold/mart_obras_tipo", "columnas_obras_disponibles", observado=0, ok=False, severidad="warn",
                      detalle="no hay C97_2_2_3_k en RENAMU: se omite el desglose de obras")

    # ---------------------------------------------------------------- 3.8 cobranza según capacidad
    with aud.etapa("gold", "gold/mart_cobranza_capacidad", fuente="SISMEPRE+RENAMU") as e:
        m = _leer(spark, "gold", "fact_indicador_muni").filter((F.col("indicador_id") == "3.5") & F.col("valido")
                                                               & F.col("categoria").isin("A", "B", "C", "D", "E"))
        cap = _leer(spark, "gold", "fact_capacidad_muni").select("ubigeo", "indice", "nivel", "tiene_cuestionario")
        j = m.join(cap.drop("nivel"), "ubigeo", "inner").filter(F.col("indice").isNotNull())
        # 3.8 = cobranza mediana por TERCIL del índice 3.9: se ordena a las municipalidades por índice
        # (desempate por ubigeo) y se parten en 3 grupos del mismo tamaño. Dentro de cada categoría
        # (para comparar solo entre pares) y en el conjunto A-E.
        etiqueta = F.when(F.col("_t") == 1, "bajo").when(F.col("_t") == 2, "medio").otherwise("alto")
        w_cat = Window.partitionBy("anio", "categoria").orderBy("indice", "ubigeo")
        w_tot = Window.partitionBy("anio").orderBy("indice", "ubigeo")
        def agrupar(df, claves):
            return df.groupBy(*claves).agg(
                F.count("*").alias("n"), _pct("valor", 0.5).alias("mediana_cobranza"),
                F.min("indice").alias("indice_min"), F.max("indice").alias("indice_max"),
                F.avg("indice").alias("indice_promedio"))
        jc = j.withColumn("_t", F.ntile(3).over(w_cat)).withColumn("nivel", etiqueta)
        jt = j.withColumn("_t", F.ntile(3).over(w_tot)).withColumn("nivel", etiqueta)
        por_cat = agrupar(jc, ["anio", "categoria", "nivel"])
        por_tot = agrupar(jt, ["anio", "nivel"]).withColumn("categoria", F.lit("A-E"))
        out = por_cat.unionByName(por_tot.select(*por_cat.columns)).withColumn("agrupacion", F.lit("tercil_indice_3.9"))
        guardar(jc.select("anio", "ubigeo", "sec_ejec", "categoria", F.col("valor").alias("cobranza"), "indice",
                          F.col("nivel").alias("tercil_en_categoria")).join(
                    jt.select("anio", "ubigeo", F.col("nivel").alias("tercil_a_e")), ["anio", "ubigeo"], "left"),
                config.ruta("gold", "fact_cobranza_capacidad_muni"), aud.run_id, coalesce=1)
        e["filas_out"] = guardar(out, config.ruta("gold", "mart_cobranza_capacidad"), aud.run_id, coalesce=1)

        from scipy.stats import spearmanr
        pdf = j.select("anio", "valor", "indice", "tiene_cuestionario").toPandas()
        filas = []
        for a, g in pdf.groupby("anio"):
            for ambito, h in (("A-E", g), ("A-E con cuestionario", g[g["tiene_cuestionario"]])):
                if len(h) >= 3 and h["valor"].nunique() > 1 and h["indice"].nunique() > 1:
                    rho = float(spearmanr(h["indice"], h["valor"])[0])
                else:
                    rho = None
                filas.append((int(a), ambito, int(len(h)), rho))
        rho_df = spark.createDataFrame(filas, "anio int, ambito string, n int, rho double")
        guardar(rho_df, config.ruta("gold", "mart_correlacion_capacidad"), aud.run_id, coalesce=1)


# ============================================================================= Controles del documento
def gold_controles(spark, aud: Auditor):
    with aud.etapa("gold", "gold/controles_documento") as e:
        obs: dict[str, float | None] = {}
        dim = _leer(spark, "gold", "dim_municipalidad").filter("en_renamu")
        obs["renamu_municipalidades"] = dim.count()
        obs["renamu_con_categoria"] = dim.filter(F.col("categoria") != "SIN").count()
        for k in CATS:
            obs[f"n_cat_{k}"] = dim.filter(F.col("categoria") == k).count()

        s = _leer(spark, "gold", "fact_siaf_muni_anio")
        for a in (2022, 2025):
            r = s.filter(F.col("anio") == a).agg(F.sum("pia").alias("pia"), F.sum("pim").alias("pim"), F.sum("recaudado").alias("rec")).first()
            if r and r["pim"]:
                obs[f"siaf_{a}_ejecucion"] = r["rec"] / r["pim"]
                if a == 2025:
                    obs["siaf_2025_pia_mm"], obs["siaf_2025_pim_mm"], obs["siaf_2025_rec_mm"] = r["pia"] / 1e6, r["pim"] / 1e6, r["rec"] / 1e6
        res = _leer(spark, "gold", "fact_indicador_resumen").filter((F.col("categoria") == "TOTAL") & (F.col("tipo_muni") == "Todos"))
        def tot(ind, anio):
            r = res.filter((F.col("indicador_id") == ind) & (F.col("anio") == anio)).first()
            return r
        for ind, key in (("3.5", "i35"), ("3.6", "i36"), ("3.7", "i37")):
            r = tot(ind, 2021)
            if r:
                obs[f"{key}_2021_n"], obs[f"{key}_2021_mediana"] = r["n"], r["A"]
                if ind == "3.6":
                    obs["i36_2021_agregado"] = r["agregado"]
        n39 = _leer(spark, "gold", "fact_indicador_muni").filter((F.col("indicador_id") == "3.9b") & F.col("valido")).count()
        obs["i39_entidades_sismepre"] = n39
        cc = _leer(spark, "gold", "mart_cobranza_capacidad").filter((F.col("anio") == 2021) & (F.col("categoria") == "A-E")).collect()
        for r in cc:
            obs[f"i38_2021_{r['nivel']}"] = r["mediana_cobranza"]
        rr = _leer(spark, "gold", "mart_correlacion_capacidad").filter((F.col("anio") == 2021) & (F.col("ambito") == "A-E")).first()
        if rr:
            obs["i38_2021_rho"] = rr["rho"]

        filas = []
        for c in config.CONTROLES:
            o = obs.get(c["clave"])
            est = aud.check("gold", "gold/controles_documento", c["clave"], observado=o, esperado=c.get("esperado"),
                            tolerancia=c["tolerancia"], severidad="warn",
                            detalle=c["descripcion"] + ("" if o is not None else " (no calculable con los datos cargados)"))
            ref = c.get("referencia_documento")
            esp = c.get("esperado")
            filas.append((c["clave"], c["descripcion"], None if o is None else float(o),
                          None if esp is None else float(esp), float(c["tolerancia"] or 0),
                          None if ref is None else float(ref), est))
        df = spark.createDataFrame(filas, "clave string, descripcion string, observado double, esperado double, "
                                          "tolerancia double, referencia_documento double, estado string")
        e["filas_out"] = guardar(df, config.ruta("gold", "controles_documento"), aud.run_id, coalesce=1)


def run(spark, aud: Auditor, anios: list[int] | None = None) -> None:
    gold_dimensiones(spark, aud)
    gold_siaf(spark, aud)
    gold_capacidad(spark, aud)
    gold_indicadores(spark, aud)
    gold_marts(spark, aud)
    gold_controles(spark, aud)
