"""Capa SILVER: datos tipados, normalizados y con controles de calidad.

Reglas (documento de indicadores, sección 2.2):
- SIAF: solo NIVEL_GOBIERNO = M, sin mancomunidades; ubigeo de 6 dígitos; monto anual = suma de 12 meses;
  vacío = 0; negativos se conservan. Un archivo por año (2025 Mensual, 2026 Diario, configurable).
- RENAMU: solo Tipomuni 1 y 2; blancos -> NULL; coma decimal -> punto.
- SISMEPRE: formularios 3A (emisión, mes 13) y 3B (recaudación: suma de 12 meses si existen o año en curso;
  si no, mes 13); si una estadística está en varias aplicaciones se usa la más reciente.
- Categoría A-G: SISMEPRE (>= 2024) -> CSV del profesor emparejado por nombre -> SISMEPRE 2019-2023 -> SIN.

Lo excluido por regla se cuenta (filas_excluidas); lo inválido va a data/quarantine (filas_rechazadas).
"""
from __future__ import annotations

import os

import pandas as pd
from pyspark import StorageLevel
from pyspark.sql import Window
from pyspark.sql import functions as F

from . import config, esquemas
from .audit import Auditor
from .spark_utils import codigo, entero, guardar, num, txt


def _leer_resolver(spark, ruta: str, spec: dict, aud: Auditor, objeto: str):
    df = spark.read.parquet(ruta)
    mapa, f_req, f_opc = esquemas.resolver(df.columns, spec)
    if f_req:
        aud.check("silver", objeto, "columnas_requeridas_presentes", observado=len(f_req), esperado=0,
                  severidad="error", detalle=f"faltan: {f_req}")
        raise ValueError(f"{objeto}: faltan columnas requeridas {f_req}. Revisa esquemas.py (alias).")
    return df, mapa


# ============================================================================= SIAF
def silver_siaf(spark, aud: Auditor, anios: list[int] | None = None) -> None:
    anios = anios or config.ANIOS
    cfg = config.SIAF
    ruta_fact = config.ruta("silver", "siaf_ingreso_anual")
    for anio in anios:
        gran = cfg["fuente_por_anio"].get(str(anio), "anual")
        origen = config.ruta("bronze", "siaf_ingreso", f"anio={anio}", f"granularidad={gran}")
        objeto = f"silver/siaf_ingreso_anual/anio={anio}"
        if not os.path.exists(origen):
            alt = [g for g in ("anual", "mensual", "diario")
                   if os.path.exists(config.ruta("bronze", "siaf_ingreso", f"anio={anio}", f"granularidad={g}"))]
            aud.check("silver", objeto, "archivo_fuente_disponible", observado=0, ok=False, severidad="error",
                      detalle=f"no hay bronze {gran} para {anio}; disponibles: {alt}")
            continue
        with aud.etapa("silver", objeto, fuente="SIAF", granularidad=gran) as e:
            b, m = _leer_resolver(spark, origen, esquemas.SIAF, aud, objeto)
            c = lambda k: F.col(m[k])  # noqa: E731

            ubigeo = F.concat(codigo(c("dep"), 2), codigo(c("prov"), 2), codigo(c("dist"), 2))
            nombre = F.upper(F.coalesce(txt(c("ejecutora_nombre")), F.lit("")))
            partes_clasif = [F.coalesce(txt(c(k)), F.lit("")) for k in
                             ("subgenerica_nombre", "subgenerica_det_nombre", "especifica_nombre",
                              "especifica_det_nombre") if k in m]
            es_predial = (F.upper(F.concat_ws(" ", *partes_clasif)).contains(cfg["palabra_predial"])
                          if partes_clasif else F.lit(False))
            if not partes_clasif:
                aud.check("silver", objeto, "clasificador_predial_disponible", observado=0, ok=False,
                          severidad="warn", detalle="sin columnas de nombre de clasificador: es_predial = False")
            monto = {k: num(c(k)) for k in ("pia", "pim", "recaudado")}
            bad = F.lit(False)
            for k in ("pia", "pim", "recaudado"):
                bad = bad | (txt(c(k)).isNotNull() & monto[k].isNull())
            mes = entero(c("mes_doc"))
            gen = F.regexp_extract(F.coalesce(txt(c("generica")), F.lit("")), r"^0*(\d+)", 1).cast("int")
            mancom = F.lit(False)
            for pal in cfg["excluir_nombre_contiene"]:
                mancom = mancom | nombre.contains(pal.upper())

            df = b.select(
                txt(c("sec_ejec")).alias("sec_ejec"), F.upper(txt(c("nivel_gobierno"))).alias("nivel"),
                nombre.alias("ejecutora_nombre"), ubigeo.alias("ubigeo"), gen.alias("generica"),
                es_predial.alias("es_predial"), mes.alias("mes"),
                F.coalesce(monto["pia"], F.lit(0.0)).alias("pia"),
                F.coalesce(monto["pim"], F.lit(0.0)).alias("pim"),
                F.coalesce(monto["recaudado"], F.lit(0.0)).alias("recaudado"),
                bad.alias("monto_malo"),
                (entero(c("ano_doc")) if "ano_doc" in m else F.lit(None).cast("int")).alias("ano_doc"),
                F.col("_archivo"),
                F.col("_corrupt_record").isNotNull().alias("fila_corrupta"),
            ).withColumn(
                "motivo",
                F.when(F.col("fila_corrupta"), "rechazado_fila_mal_formada")
                 .when(F.col("nivel") != cfg["nivel_gobierno"], "excluido_nivel_no_municipal")
                 .when(mancom, "excluido_mancomunidad")
                 .when(F.col("sec_ejec").isNull(), "rechazado_sec_ejec_vacio")
                 .when(~F.col("ubigeo").rlike("^[0-9]{6}$") | F.col("ubigeo").isNull(), "rechazado_ubigeo_invalido")
                 .when(F.col("generica").isNull(), "rechazado_generica_invalida")
                 .when(F.col("mes").isNull() | (F.col("mes") < 1) | (F.col("mes") > 12), "rechazado_mes_invalido")
                 .when(F.col("monto_malo"), "rechazado_monto_no_numerico")
                 .otherwise("ok")
            ).persist(StorageLevel.DISK_ONLY)

            try:
                resumen = {r["motivo"]: r for r in df.groupBy("motivo").agg(
                    F.count("*").alias("n"), F.sum("recaudado").alias("rec"), F.sum("pim").alias("pim"),
                    F.sum("pia").alias("pia")).collect()}
                n_in = sum(r["n"] for r in resumen.values())
                n_ok = resumen.get("ok", {"n": 0})["n"] if "ok" in resumen else 0
                n_exc = sum(r["n"] for k, r in resumen.items() if k.startswith("excluido"))
                n_rech = sum(r["n"] for k, r in resumen.items() if k.startswith("rechazado"))
                e.update(filas_in=n_in, filas_excluidas=n_exc, filas_rechazadas=n_rech,
                         detalle={k: r["n"] for k, r in resumen.items()})
                aud.check("silver", objeto, "conciliacion_in_ok_excl_rech", observado=n_ok + n_exc + n_rech,
                          esperado=n_in, tolerancia=0, severidad="error")
                aud.check("silver", objeto, "pct_filas_rechazadas", observado=round(n_rech / n_in, 6) if n_in else 0,
                          esperado=0, tolerancia=0.001, severidad="warn",
                          detalle="rechazadas / filas leídas (umbral 0,1%)")
                for k, r in resumen.items():
                    if k.startswith("excluido"):
                        aud.check("silver", objeto, f"filas_{k}", observado=r["n"],
                                  detalle="excluidas por regla de negocio (no es error)")

                if n_rech:
                    (df.filter(F.col("motivo").startswith("rechazado")).limit(100000)
                       .withColumn("anio", F.lit(anio)).withColumn("_run_id", F.lit(aud.run_id))
                       .write.mode("overwrite").parquet(config.ruta("quarantine", "siaf_rechazados", f"anio={anio}")))

                ok = df.filter(F.col("motivo") == "ok")
                stats = ok.agg(
                    F.sum(F.when(F.col("recaudado") < 0, 1).otherwise(0)).alias("rec_neg"),
                    F.min("mes").alias("mes_min"), F.max("mes").alias("mes_max"),
                    F.countDistinct("mes").alias("n_meses"),
                    F.sum(F.when(F.col("ano_doc").isNotNull() & (F.col("ano_doc") != anio), 1).otherwise(0)).alias("ano_doc_distinto"),
                    F.countDistinct("sec_ejec").alias("n_entidades"),
                ).first()
                parcial = anio in config.ANIOS_PARCIALES
                aud.check("silver", objeto, "meses_con_dato", observado=stats["n_meses"],
                          esperado=None if parcial else 12, severidad="warn",
                          detalle=f"mes_max={stats['mes_max']}; año parcial={parcial}")
                aud.check("silver", objeto, "filas_recaudado_negativo", observado=stats["rec_neg"],
                          detalle="se conservan (regla del documento)")
                aud.check("silver", objeto, "ano_doc_distinto_del_archivo", observado=stats["ano_doc_distinto"],
                          esperado=0, tolerancia=0, severidad="warn")
                aud.check("silver", objeto, "entidades_municipales", observado=stats["n_entidades"])

                fact = (ok.groupBy("sec_ejec", "ubigeo", "generica", "es_predial")
                        .agg(F.first("ejecutora_nombre").alias("ejecutora_nombre"),
                             # montos en soles: se redondean a céntimos (evita 1.459.291,9999… frente a 1.459.292)
                             F.round(F.sum("pia"), 2).alias("pia"), F.round(F.sum("pim"), 2).alias("pim"),
                             F.round(F.sum("recaudado"), 2).alias("recaudado"),
                             F.count("*").alias("n_registros"), F.countDistinct("mes").alias("meses_con_dato"),
                             F.max("mes").alias("mes_max"))
                        .withColumn("granularidad_fuente", F.lit(gran))
                        .withColumn("anio_parcial", F.lit(parcial)))
                e["filas_out"] = guardar(fact, f"{ruta_fact}/anio={anio}", aud.run_id)

                tot = spark.read.parquet(f"{ruta_fact}/anio={anio}").agg(F.sum("recaudado").alias("rec"),
                                                                         F.sum("pim").alias("pim")).first()
                esp = resumen.get("ok", {"rec": 0, "pim": 0}) if "ok" in resumen else {"rec": 0, "pim": 0}
                aud.check("silver", objeto, "control_total_recaudado_bronze_vs_silver", observado=tot["rec"] or 0,
                          esperado=esp["rec"] or 0, tolerancia=1.0, severidad="error",
                          detalle="suma de MONTO_RECAUDADO antes y después de agregar (S/)")
                aud.check("silver", objeto, "control_total_pim_bronze_vs_silver", observado=tot["pim"] or 0,
                          esperado=esp["pim"] or 0, tolerancia=1.0, severidad="error")
            finally:
                df.unpersist()

    # 2025/2026: Diario vs Mensual (solo informativo)
    _comparar_diario_mensual(spark, aud, anios)


def _comparar_diario_mensual(spark, aud: Auditor, anios: list[int]) -> None:
    for anio in anios:
        d = config.ruta("bronze", "siaf_ingreso", f"anio={anio}", "granularidad=diario")
        mth = config.ruta("bronze", "siaf_ingreso", f"anio={anio}", "granularidad=mensual")
        if not (os.path.exists(d) and os.path.exists(mth)):
            continue
        tot = {}
        for nombre, ruta_ in (("diario", d), ("mensual", mth)):
            b = spark.read.parquet(ruta_)
            mapa, _, _ = esquemas.resolver(b.columns, esquemas.SIAF)
            if "recaudado" not in mapa or "nivel_gobierno" not in mapa:
                continue
            r = b.filter(F.upper(txt(mapa["nivel_gobierno"])) == config.SIAF["nivel_gobierno"]) \
                 .agg(F.sum(num(mapa["recaudado"])).alias("r"), F.max(entero(mapa["mes_doc"])).alias("mes")).first()
            tot[nombre] = (r["r"] or 0.0, r["mes"])
        if len(tot) == 2:
            usado = config.SIAF["fuente_por_anio"].get(str(anio), "anual")
            dif = tot["diario"][0] - tot["mensual"][0]
            aud.check("silver", f"silver/siaf_ingreso_anual/anio={anio}", "diario_vs_mensual_recaudado",
                      observado=round(dif, 2), detalle=(f"diario={tot['diario'][0]:,.0f} (mes máx {tot['diario'][1]}); "
                      f"mensual={tot['mensual'][0]:,.0f} (mes máx {tot['mensual'][1]}); usado={usado}"))


# ============================================================================= RENAMU
def silver_renamu(spark, aud: Auditor) -> None:
    objeto = "silver/renamu_perfil"
    cfgr = config.RENAMU
    with aud.etapa("silver", objeto, fuente="RENAMU") as e:
        origen = config.ruta("bronze", "renamu", "base")
        b, m = _leer_resolver(spark, origen, esquemas.RENAMU, aud, objeto)

        # celdas en blanco (informativo; el documento reporta 32,7 %)
        pdf = pd.read_parquet(origen)
        datos = pdf.drop(columns=[c for c in pdf.columns if c.startswith("_")])
        total = datos.size
        blancos = int((datos.fillna("").astype(str).apply(lambda s: s.str.strip() == "")).to_numpy().sum())
        aud.check("silver", objeto, "pct_celdas_en_blanco", observado=round(blancos / total, 4) if total else None,
                  detalle="blancos o espacios; se convierten a NULL en las columnas usadas")

        enteros = {"tipomuni", "p16_5", "p17_7", "p31_3", "p32", "p32_1_t", "p33a", "p16_4"}
        textos = {"departamento", "provincia", "distrito", "municipalidad", "idmunici"}
        cols = [codigo(F.col(m["ubigeo"]), 6).alias("ubigeo")]
        for k, real in m.items():
            if k == "ubigeo":
                continue
            if k in enteros:
                cols.append(entero(F.col(real)).alias(k))
            elif k in textos:
                cols.append(txt(F.col(real)).alias(k))
            else:
                cols.append(num(F.col(real)).alias(k))
        cols.append(F.col("_corrupt_record").isNotNull().alias("_fila_corrupta"))
        df = b.select(*cols)

        n_in = df.count()
        validos = cfgr["tipomuni_validos"]
        excl = df.filter(~F.col("tipomuni").isin(validos) | F.col("tipomuni").isNull())
        n_excl = excl.count()
        rech = df.filter(F.col("tipomuni").isin(validos) & (F.col("ubigeo").isNull() | ~F.col("ubigeo").rlike("^[0-9]{6}$") | F.col("_fila_corrupta")))
        n_rech = rech.count()
        if n_rech:
            rech.write.mode("overwrite").parquet(config.ruta("quarantine", "renamu_rechazados"))
        ok = df.filter(F.col("tipomuni").isin(validos) & F.col("ubigeo").rlike("^[0-9]{6}$") & ~F.col("_fila_corrupta")).drop("_fila_corrupta")

        w = Window.partitionBy("ubigeo").orderBy(F.col("c96").desc_nulls_last())
        dup = ok.groupBy("ubigeo").count().filter("count > 1").count()
        ok = ok.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")

        z = lambda k: F.coalesce(F.col(k), F.lit(0.0)) if k in ok.columns else F.lit(0.0)  # noqa: E731
        ok = (ok.withColumn("tipo_muni", F.when(F.col("tipomuni") == 1, "Provincial").otherwise("Distrital"))
              .withColumn("usa_srtm", F.coalesce((F.col("p16_5") == 5).cast("int"), F.lit(0)))
              .withColumn("tiene_sist_renta", F.coalesce((F.col("p17_7") == 7).cast("int"), F.lit(0)))
              .withColumn("personal_exclusivo", F.coalesce((F.col("p32") == 1).cast("int"), F.lit(0)))
              .withColumn("area_coactiva", F.coalesce(F.col("p33a").isin(1, 2).cast("int"), F.lit(0)))
              .withColumn("pago_linea", F.coalesce((F.col("p31_3") == 3).cast("int"), F.lit(0)))
              .withColumn("sub_renamu", (F.col("usa_srtm") + F.col("tiene_sist_renta") + F.col("personal_exclusivo")
                                         + F.col("area_coactiva") + F.col("pago_linea")) / 5.0)
              .withColumn("ingresos_sin_financiamiento", F.col("c96") - z("c96_4")))
        e["filas_in"], e["filas_excluidas"], e["filas_rechazadas"] = n_in, n_excl, n_rech
        e["filas_out"] = guardar(ok, config.ruta("silver", "renamu_perfil"), aud.run_id, coalesce=1)

        s = spark.read.parquet(config.ruta("silver", "renamu_perfil"))
        n = s.count()
        aud.check("silver", objeto, "conciliacion_in_ok_excl_rech", observado=n + n_excl + n_rech + dup, esperado=n_in,
                  tolerancia=0, severidad="error")
        aud.check("silver", objeto, "municipalidades_renamu", observado=n, esperado=1874, tolerancia=0,
                  severidad="warn", detalle="el documento reporta 1.874 (provinciales + distritales)")
        aud.check("silver", objeto, "ubigeo_duplicado", observado=dup, esperado=0, tolerancia=0, severidad="warn")
        tol = config.UMBRALES["cuadre_renamu_soles"]
        c96 = s.filter(F.abs(F.col("c96") - (z("c96_1") + z("c96_2") + z("c96_3") + z("c96_4"))) > tol).count()
        c97 = s.filter(F.abs(F.col("c97") - (z("c97_1") + z("c97_2") + z("c97_3"))) > tol).count()
        aud.check("silver", objeto, "cuadre_c96_con_componentes", observado=c96, esperado=0, tolerancia=0,
                  severidad="warn", detalle="C96 = C96_1+C96_2+C96_3+C96_4 (tolerancia S/ 1)")
        aud.check("silver", objeto, "cuadre_c97_con_componentes", observado=c97, esperado=0, tolerancia=0,
                  severidad="warn", detalle="C97 = C97_1+C97_2+C97_3 (tolerancia S/ 1)")
        aud.check("silver", objeto, "c96_c97_mayores_que_cero",
                  observado=s.filter((F.col("c96") <= 0) | F.col("c96").isNull() | (F.col("c97") <= 0) | F.col("c97").isNull()).count(),
                  esperado=0, tolerancia=0, severidad="warn")
        if "p16_4" in s.columns:
            aud.check("silver", objeto, "p16_4_valores_distintos", observado=s.select("p16_4").distinct().count(),
                      detalle="el documento indica que es constante (4)")
        aud.check("silver", objeto, "personal_exclusivo_fuera_de_rango",
                  observado=s.filter((F.col("personal_exclusivo") == 1) & ((F.col("p32_1_t") > 500) | (F.col("p32_1_t") <= 0) | F.col("p32_1_t").isNull())).count(),
                  detalle="P32=1 con P32_1_T fuera de 1..500: se excluyen de 3.7")


# ============================================================================= SISMEPRE
_MONTOS = ["emision", "rec_act_ord", "rec_act_coa", "rec_ant_ord", "rec_ant_coa"]


def silver_sismepre(spark, aud: Auditor) -> None:
    cfgs = config.SISMEPRE
    # ---------------------------------------------------------------- catálogo de formularios
    obj = "silver/sismepre_formulario"
    with aud.etapa("silver", obj, fuente="SISMEPRE") as e:
        b, m = _leer_resolver(spark, config.ruta("bronze", "sismepre", "rentas_formulario"),
                              esquemas.SISMEPRE["rentas_formulario"], aud, obj)
        f = b.select(entero(m["ano_aplicacion"]).alias("ano_aplicacion"), entero(m["periodo"]).alias("periodo"),
                     entero(m["formulario_id"]).alias("formulario_id"),
                     txt(m["abreviatura"]).alias("abreviatura"),
                     (txt(m["titulo"]) if "titulo" in m else F.lit(None).cast("string")).alias("titulo"))
        f = f.withColumn("form_codigo", F.upper(F.regexp_extract(
            F.coalesce(F.col("abreviatura"), F.lit("")), r"(?i)(?<![0-9A-Za-z])(3[ABCD])(?![0-9A-Za-z])", 1)))
        f = f.withColumn("form_codigo", F.when(F.col("form_codigo") == "", None).otherwise(F.col("form_codigo")))
        e["filas_in"] = f.count()
        dup = f.groupBy("ano_aplicacion", "periodo", "formulario_id").count().filter("count > 1").count()
        f = f.dropDuplicates(["ano_aplicacion", "periodo", "formulario_id"])
        e["filas_out"] = guardar(f, config.ruta("silver", "sismepre_formulario"), aud.run_id, coalesce=1)
        aud.check("silver", obj, "llave_formulario_duplicada", observado=dup, esperado=0, tolerancia=0, severidad="warn")
        aud.check("silver", obj, "formularios_3A_3B_presentes",
                  observado=f.filter(F.col("form_codigo").isin("3A", "3B")).count(), ok=f.filter(F.col("form_codigo").isin("3A", "3B")).count() > 0,
                  severidad="error")

    # ---------------------------------------------------------------- estadística de predial
    obj = "silver/sismepre_predial_anual"
    with aud.etapa("silver", obj, fuente="SISMEPRE") as e:
        b, m = _leer_resolver(spark, config.ruta("bronze", "sismepre", "rentas_esat_estadistica_atm"),
                              esquemas.SISMEPRE["rentas_esat_estadistica_atm"], aud, obj)
        disp = [k for k in _MONTOS if k in m]
        if not disp:
            raise ValueError(f"{obj}: no hay ninguna columna de monto (MON_EMISIONPREDIAL_AFECTO, MON_RECAUDACTUAL_*...)")
        faltan = [k for k in _MONTOS if k not in m]
        aud.check("silver", obj, "columnas_de_monto_disponibles", observado=len(disp), esperado=len(_MONTOS),
                  severidad="warn", detalle=f"faltan: {faltan}" if faltan else None)
        sel = [txt(m["sec_ejec"]).alias("sec_ejec"), entero(m["ano_aplicacion"]).alias("ano_aplicacion"),
               entero(m["periodo"]).alias("periodo"), entero(m["formulario_id"]).alias("formulario_id"),
               entero(m["ano_estadistica"]).alias("anio"), entero(m["mes_estadistica"]).alias("mes"),
               (codigo(m["ubigeo"], 6) if "ubigeo" in m else F.lit(None).cast("string")).alias("ubigeo")]
        sel += [num(m[k]).alias(k) for k in disp]
        d = b.select(*sel)
        n_raw = d.count()
        d = d.filter(F.col("anio").between(config.ANIO_INI, config.ANIO_FIN) & F.col("mes").between(1, 13)
                     & F.col("sec_ejec").isNotNull())
        n_rango = d.count()
        form = spark.read.parquet(config.ruta("silver", "sismepre_formulario")).select(
            "ano_aplicacion", "periodo", "formulario_id", "form_codigo")
        d = d.join(F.broadcast(form), ["ano_aplicacion", "periodo", "formulario_id"], "left")
        # Esquema antiguo (aplicaciones 2017-2019): FORMULARIO_ID = 0, una sola fila anual (mes 13) con
        # emisión Y recaudación (estadísticas 2011-2019). Se usa como 3A y como 3B a la vez.
        d0 = d.filter(F.col("formulario_id") == 0)
        n_antiguo = d0.count()
        aud.check("silver", obj, "filas_esquema_antiguo_formulario_0", observado=n_antiguo,
                  detalle="aplicaciones 2017-2019: una fila anual con emisión y recaudación; se usa como 3A y 3B")
        d = (d.filter(F.col("formulario_id") != 0)
             .unionByName(d0.withColumn("form_codigo", F.lit("3A")))
             .unionByName(d0.withColumn("form_codigo", F.lit("3B"))))
        sin_form = d.filter(F.col("form_codigo").isNull()).count()
        aud.check("silver", obj, "filas_sin_formulario_en_catalogo", observado=sin_form, detalle="formularios que no son de predial (2A-2F, 4A-4E) o no están en rentas_formulario; no se usan")
        d = d.filter(F.col("form_codigo").isin("3A", "3B"))
        n_form = d.count()
        todo_cero = F.lit(True)
        for k in disp:
            todo_cero = todo_cero & (F.coalesce(F.col(k), F.lit(0.0)) == 0)
        n_ceros = d.filter(todo_cero).count()
        aud.check("silver", obj, "pct_filas_todo_cero", observado=round(n_ceros / n_form, 4) if n_form else None,
                  detalle="tabla escasa: el documento reporta 31,8 %; se excluyen (cero = no reportó)")
        d = d.filter(~todo_cero)
        # una sola aplicación por (entidad, año, mes, formulario): la más reciente
        w = Window.partitionBy("sec_ejec", "anio", "mes", "form_codigo").orderBy(
            F.col("ano_aplicacion").desc(), F.col("periodo").desc())
        antes = d.count()
        d = d.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")
        despues = d.count()
        aud.check("silver", obj, "filas_descartadas_por_aplicacion_antigua", observado=antes - despues,
                  detalle="misma estadística en varias aplicaciones: se usa la más reciente")

        mes_total = cfgs["mes_total_anual"]
        llaves = ["sec_ejec", "anio", "form_codigo"]
        m13 = d.filter(F.col("mes") == mes_total).groupBy(*llaves).agg(
            *[F.first(k).alias(f"{k}_13") for k in disp], F.max("ubigeo").alias("ubigeo_13"))
        s12 = d.filter(F.col("mes").between(1, 12)).groupBy(*llaves).agg(
            F.countDistinct("mes").alias("n_meses"), *[F.sum(k).alias(f"{k}_12") for k in disp],
            F.max("ubigeo").alias("ubigeo_12"))
        j = m13.join(s12, llaves, "full_outer")
        # Recaudación (3B): se usa la SUMA DE LOS MESES cuando el año tiene los 12 meses o es el año en curso
        # (desde 2024 el mes 13 no cuadra con los meses: 2024 = S/ 1.183 M en mes 13 vs S/ 1.972 M en meses).
        # Si no, el mes 13. Emisión (3A) y saldos: el mes 13 (son cifras anuales).
        en_curso = F.col("anio").isin(*sorted(config.ANIOS_PARCIALES)) if config.ANIOS_PARCIALES else F.lit(False)
        usa_meses = (F.col("form_codigo") == "3B") & F.col("n_meses").isNotNull() & ((F.col("n_meses") == 12) | en_curso)
        hay13 = F.col(f"{disp[0]}_13").isNotNull()
        anual = j.select(*llaves, F.coalesce("ubigeo_13", "ubigeo_12").alias("ubigeo"), "n_meses",
                         hay13.alias("hay_mes13"),
                         *[F.when(usa_meses, F.col(f"{k}_12")).otherwise(
                             F.coalesce(F.col(f"{k}_13"), F.when(F.col("n_meses") == 12, F.col(f"{k}_12")))).alias(k) for k in disp],
                         F.when(usa_meses & (F.col("n_meses") == 12), "suma12").when(usa_meses, "suma_meses_en_curso")
                          .when(hay13, "mes13").when(F.col("n_meses") == 12, "suma12").alias("fuente_valor"),
                         *[F.col(f"{k}_13").alias(f"{k}__m13") for k in disp],
                         *[F.col(f"{k}_12").alias(f"{k}__s12") for k in disp])
        # el mes 13 vs suma de 12 meses: cuántos difieren más de 5 % (informativo)
        ref = disp[1] if len(disp) > 1 else disp[0]
        comp = anual.filter(F.col(f"{ref}__m13").isNotNull() & (F.col("n_meses") == 12) & (F.col(f"{ref}__s12") > 0))
        n_comp = comp.count()
        n_dif = comp.filter(F.abs(F.col(f"{ref}__m13") / F.col(f"{ref}__s12") - 1) > 0.05).count()
        aud.check("silver", obj, "mes13_vs_suma12_difieren_mas_5pct", observado=n_dif,
                  detalle=f"de {n_comp} casos comparables; recaudación: suma de 12 meses si existen, si no mes 13")
        anual = anual.filter(F.col("fuente_valor").isNotNull()).drop(*[c for c in anual.columns if "__" in c])

        a3 = anual.filter(F.col("form_codigo") == "3A").select("sec_ejec", "anio", "ubigeo",
                                                                *[k for k in disp if k == "emision"],
                                                                F.col("fuente_valor").alias("fuente_emision"))
        recs = [k for k in disp if k.startswith("rec_")]
        a3b = anual.filter(F.col("form_codigo") == "3B").select(
            "sec_ejec", "anio", F.col("ubigeo").alias("ubigeo_b"), *recs,
            F.col("fuente_valor").alias("fuente_rec"), F.col("n_meses").alias("n_meses_rec"))
        pred = a3.join(a3b, ["sec_ejec", "anio"], "full_outer")
        pred = pred.withColumn("ubigeo", F.coalesce("ubigeo", "ubigeo_b")).drop("ubigeo_b")
        for k in _MONTOS:  # esquema estable aunque falte alguna columna en la fuente
            if k not in pred.columns:
                pred = pred.withColumn(k, F.lit(None).cast("double"))
        recs = [k for k in _MONTOS if k.startswith("rec_")]
        if recs:
            suma = sum((F.coalesce(F.col(k), F.lit(0.0)) for k in recs), F.lit(0.0))
            hay = F.lit(False)
            for k in recs:
                hay = hay | F.col(k).isNotNull()
            pred = pred.withColumn("predial_total", F.when(hay, suma))
        else:
            pred = pred.withColumn("predial_total", F.lit(None).cast("double"))
        e.update(filas_in=n_raw, filas_excluidas=n_raw - n_form - sin_form + n_ceros + (antes - despues),
                 filas_rechazadas=sin_form)
        e["filas_out"] = guardar(pred, config.ruta("silver", "sismepre_predial_anual"), aud.run_id, coalesce=1)
        p = spark.read.parquet(config.ruta("silver", "sismepre_predial_anual"))
        aud.check("silver", obj, "filas_fuera_del_rango_de_anios", observado=n_raw - n_rango,
                  detalle=f"ANO_ESTADISTICA fuera de {config.ANIO_INI}-{config.ANIO_FIN}")
        for a in range(config.ANIO_INI, config.ANIO_FIN + 1):
            aud.check("silver", obj, f"entidades_con_predial_{a}", observado=p.filter(F.col("anio") == a).select("sec_ejec").distinct().count())
        aud.check("silver", obj, "llave_entidad_anio_duplicada",
                  observado=p.groupBy("sec_ejec", "anio").count().filter("count > 1").count(), esperado=0,
                  tolerancia=0, severidad="error")

    # ---------------------------------------------------------------- categoría A-G
    obj = "silver/sismepre_categoria"
    with aud.etapa("silver", obj, fuente="SISMEPRE") as e:
        b, m = _leer_resolver(spark, config.ruta("bronze", "sismepre", "rentas_entidad_estado"),
                              esquemas.SISMEPRE["rentas_entidad_estado"], aud, obj)
        c = b.select(txt(m["sec_ejec"]).alias("sec_ejec"), entero(m["ano_aplicacion"]).alias("ano_aplicacion"),
                     (entero(m["periodo"]) if "periodo" in m else F.lit(0)).alias("periodo"),
                     F.upper(txt(m["clasificacion"])).alias("clasificacion"))
        e["filas_in"] = c.count()
        validas = cfgs["categorias_validas"]
        desde = c.filter(F.col("ano_aplicacion") >= cfgs["anio_min_categoria"])
        aud.check("silver", obj, "filas_anteriores_a_2019_descartadas",
                  observado=c.filter(F.col("ano_aplicacion") < cfgs["anio_min_categoria"]).count(),
                  detalle="esquema de categorías anterior a 2019 no comparable")
        invalidas = desde.filter(~F.col("clasificacion").isin(validas) | F.col("clasificacion").isNull())
        n_inv = invalidas.count()
        aud.check("silver", obj, "clasificacion_fuera_de_A_G", observado=n_inv, esperado=0, tolerancia=0, severidad="warn")
        v = desde.filter(F.col("clasificacion").isin(validas) & F.col("sec_ejec").isNotNull())
        cambian = v.groupBy("sec_ejec").agg(F.countDistinct("clasificacion").alias("n")).filter("n > 1").count()
        aud.check("silver", obj, "entidades_que_cambian_de_categoria", observado=cambian,
                  detalle="se usa la aplicación más reciente")
        w = Window.partitionBy("sec_ejec").orderBy(F.col("ano_aplicacion").desc(), F.col("periodo").desc())
        desde = config.CATEGORIA_REGLA["sismepre_desde"]
        # categoria_sismepre: aplicación más reciente >= 2024 (esquema vigente; es la que usa la meta hoy)
        # categoria_sismepre_antigua: aplicación más reciente 2019-2023 (solo respaldo, va después del CSV)
        reciente = (v.filter(F.col("ano_aplicacion") >= desde).withColumn("_rn", F.row_number().over(w))
                    .filter("_rn = 1").select("sec_ejec", F.col("clasificacion").alias("categoria_sismepre"),
                                              F.col("ano_aplicacion").alias("ano_aplicacion_categoria")))
        antigua = (v.filter(F.col("ano_aplicacion") < desde).withColumn("_rn", F.row_number().over(w))
                   .filter("_rn = 1").select("sec_ejec", F.col("clasificacion").alias("categoria_sismepre_antigua"),
                                             F.col("ano_aplicacion").alias("ano_aplicacion_antigua")))
        cat = reciente.join(antigua, "sec_ejec", "full_outer")
        e["filas_rechazadas"] = n_inv
        e["filas_out"] = guardar(cat, config.ruta("silver", "sismepre_categoria"), aud.run_id, coalesce=1)

    # ---------------------------------------------------------------- cuestionario
    obj = "silver/sismepre_cuestionario"
    cq = config.CUESTIONARIO
    with aud.etapa("silver", obj, fuente="SISMEPRE") as e:
        b, m = _leer_resolver(spark, config.ruta("bronze", "sismepre", "rentas_respuestas"),
                              esquemas.SISMEPRE["rentas_respuestas"], aud, obj)
        mapa_p = [(pid, pr) for pr, ids in cq["practicas"].items() for pid in ids]
        tabla_p = spark.createDataFrame(mapa_p, ["pregunta_id", "practica"])
        r = b.select(txt(m["sec_ejec"]).alias("sec_ejec"), entero(m["ano_aplicacion"]).alias("ano_aplicacion"),
                     entero(m["pregunta_id"]).alias("pregunta_id"),
                     (entero(m["periodo"]) if "periodo" in m else F.lit(0)).alias("periodo"),
                     F.upper(txt(m["respuesta_texto"])).alias("resp"),
                     F.col("_corrupt_record").isNotNull().alias("corrupta"))
        e["filas_in"] = r.count()
        n_corr = r.filter("corrupta").count()
        aud.check("silver", obj, "filas_mal_formadas_descartadas", observado=n_corr,
                  detalle="rentas_respuestas trae filas mal formadas: se descartan y se cuentan")
        r = r.filter(~F.col("corrupta") & (F.col("ano_aplicacion") == cq["aplicacion"]))
        r = r.join(F.broadcast(tabla_p), "pregunta_id", "inner")
        r_sn = r.filter(F.col("resp").isin("S", "N"))
        aud.check("silver", obj, "respuestas_distintas_de_S_N", observado=r.count() - r_sn.count(),
                  detalle="se descartan (solo Sí/No)")
        w = Window.partitionBy("sec_ejec", "pregunta_id").orderBy(F.col("periodo").desc())
        q = (r_sn.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1")
             .select("sec_ejec", "pregunta_id", "practica", (F.col("resp") == "S").cast("int").alias("es_si")))
        e["filas_excluidas"] = n_corr
        e["filas_out"] = guardar(q, config.ruta("silver", "sismepre_cuestionario"), aud.run_id, coalesce=1)
        aud.check("silver", obj, "entidades_que_responden", observado=q.select("sec_ejec").distinct().count(),
                  esperado=406, tolerancia=0, severidad="warn", detalle="el documento reporta 406 en la aplicación 2022")

    # ---------------------------------------------------------------- catálogo de preguntas (consulta)
    obj = "silver/sismepre_preguntas"
    with aud.etapa("silver", obj, fuente="SISMEPRE") as e:
        b, m = _leer_resolver(spark, config.ruta("bronze", "sismepre", "rentas_preguntas"),
                              esquemas.SISMEPRE["rentas_preguntas"], aud, obj)
        p = b.select(*[(entero(m[k]) if k in ("pregunta_id", "ano_aplicacion", "periodo", "formulario_id", "tipo_cuestionario_id") else txt(m[k])).alias(k)
                       for k in m]).withColumn("descripcion", F.regexp_replace(F.col("descripcion"), "<[^>]+>", " ")
                                               if "descripcion" in m else F.lit(None))
        e["filas_in"] = p.count()
        e["filas_out"] = guardar(p, config.ruta("silver", "sismepre_preguntas"), aud.run_id, coalesce=1)


# ============================================================================= Categoría final
def _asignar_categoria(spark, aud: Auditor, obj: str, puente):
    """Categoría A-G por SEC_EJEC, en este orden de prioridad:
       1) SISMEPRE, aplicación más reciente >= 2024 (fuente oficial de la meta)
       2) CSV de categorías del profesor (solo trae NOMBRE: se empareja con el nombre del SIAF,
          ver categorias_csv.py; los homónimos se resuelven por posición en el archivo)
       3) SISMEPRE 2019-2023 (entidades que ya no reportan)   4) SIN
    """
    from . import categorias_csv

    cat = spark.read.parquet(config.ruta("silver", "sismepre_categoria"))
    puente = puente.join(cat, "sec_ejec", "left")
    ruta_csv = config.ruta("bronze", "categorias_csv")
    pares = {}
    if os.path.exists(ruta_csv):
        pdf = pd.read_parquet(ruta_csv)                  # un solo archivo pequeño: conserva el orden original
        cols = [c for c in pdf.columns if not c.startswith("_")]
        filas = list(zip(pdf[cols[0]].astype(str), pdf[cols[1]].astype(str)))
        munis = [(r["sec_ejec"], r["ejecutora_nombre"], r["ubigeo"]) for r in
                 puente.filter(F.col("ejecutora_nombre").isNotNull() & F.col("ubigeo").rlike("^[0-9]{6}$"))
                 .select("sec_ejec", "ejecutora_nombre", "ubigeo").collect()]
        pares, est = categorias_csv.emparejar(filas, munis)
        for k, val in est.items():
            if k != "nombres_sin_pareja":
                aud.check("silver", obj, f"csv_categorias_{k}", observado=val)
        aud.check("silver", obj, "csv_categorias_ejemplos_sin_pareja", observado=len(est["nombres_sin_pareja"]),
                  detalle="; ".join(est["nombres_sin_pareja"])[:500])
    else:
        aud.check("silver", obj, "csv_categorias_disponible", observado=0, ok=False, severidad="warn",
                  detalle="sin CSV en bronze: solo SISMEPRE")
    csv_df = spark.createDataFrame([(s_, c, m) for s_, (c, m) in pares.items()],
                                   "sec_ejec string, categoria_csv string, metodo_csv string")
    puente = puente.join(csv_df, "sec_ejec", "left")
    validas = config.CATEGORIAS
    csv_ok = F.when(F.col("categoria_csv").isin(validas), F.col("categoria_csv"))
    puente = (puente.withColumn("categoria", F.coalesce("categoria_sismepre", csv_ok, "categoria_sismepre_antigua"))
              .withColumn("fuente_categoria",
                          F.when(F.col("categoria_sismepre").isNotNull(), "SISMEPRE")
                          .when(csv_ok.isNotNull(), "CSV_PROFESOR")
                          .when(F.col("categoria_sismepre_antigua").isNotNull(), "SISMEPRE_2019_2023")
                          .otherwise("SIN")))
    comp = puente.filter(F.col("categoria_sismepre").isNotNull() & csv_ok.isNotNull())
    n_comp = comp.count()
    n_igual = comp.filter(F.col("categoria_sismepre") == F.col("categoria_csv")).count()
    aud.check("silver", obj, "csv_vs_sismepre_misma_categoria", observado=round(n_igual / n_comp, 4) if n_comp else None,
              esperado=0.99, tolerancia=0.01, severidad="warn",
              detalle=f"{n_igual} de {n_comp} entidades con ambas fuentes: valida el emparejamiento por nombre")
    return puente


# ============================================================================= Dimensión de municipalidades
def silver_dim_municipalidad(spark, aud: Auditor) -> None:
    obj = "silver/dim_municipalidad"
    with aud.etapa("silver", obj, fuente="SIAF+SISMEPRE+RENAMU") as e:
        fact = spark.read.parquet(config.ruta("silver", "siaf_ingreso_anual"))
        siaf = fact.groupBy("anio", "sec_ejec", "ubigeo").agg(F.max("ejecutora_nombre").alias("ejecutora_nombre"),
                                                                F.sum("pim").alias("pim"))
        w = Window.partitionBy("sec_ejec").orderBy(F.col("anio").desc(), F.col("pim").desc())
        br_siaf = (siaf.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1")
                   .select("sec_ejec", F.col("ubigeo").alias("ubigeo_siaf"), "ejecutora_nombre",
                           F.col("anio").alias("anio_siaf")))
        n_ubi_multi = siaf.groupBy("sec_ejec").agg(F.countDistinct("ubigeo").alias("n")).filter("n > 1").count()
        aud.check("silver", obj, "sec_ejec_con_mas_de_un_ubigeo", observado=n_ubi_multi, esperado=0, tolerancia=0,
                  severidad="warn", detalle="puente SIAF: una entidad debería tener un solo ubigeo")

        pred = spark.read.parquet(config.ruta("silver", "sismepre_predial_anual"))
        br_sis = (pred.filter(F.col("ubigeo").isNotNull()).groupBy("sec_ejec").agg(F.max("ubigeo").alias("ubigeo_sis")))
        puente = br_siaf.join(br_sis, "sec_ejec", "full_outer") \
            .withColumn("ubigeo", F.coalesce("ubigeo_siaf", "ubigeo_sis"))
        discrepan = puente.filter(F.col("ubigeo_siaf").isNotNull() & F.col("ubigeo_sis").isNotNull()
                                  & (F.col("ubigeo_siaf") != F.col("ubigeo_sis"))).count()
        aud.check("silver", obj, "ubigeo_siaf_distinto_de_sismepre", observado=discrepan, esperado=0, tolerancia=0,
                  severidad="warn", detalle="se prioriza el ubigeo del SIAF")

        puente = _asignar_categoria(spark, aud, obj, puente)
        guardar(puente.select("sec_ejec", "ubigeo", "ejecutora_nombre", "categoria", "fuente_categoria"),
                config.ruta("silver", "puente_entidad"), aud.run_id, coalesce=1)

        ren = spark.read.parquet(config.ruta("silver", "renamu_perfil"))
        nombres = [c for c in ("departamento", "provincia", "distrito", "municipalidad") if c in ren.columns]
        ren_b = ren.select("ubigeo", "tipomuni", "tipo_muni", *nombres).withColumn("en_renamu", F.lit(True))
        w2 = Window.partitionBy("ubigeo").orderBy(F.col("anio_siaf").desc_nulls_last(), F.col("sec_ejec"))
        ent = (puente.filter(F.col("ubigeo").isNotNull())
               .withColumn("n_sec_ejec_ubigeo", F.count("*").over(Window.partitionBy("ubigeo")))
               .withColumn("_rn", F.row_number().over(w2)).filter("_rn = 1").drop("_rn")
               .withColumn("en_entidades", F.lit(True)))
        multi = ent.filter(F.col("n_sec_ejec_ubigeo") > 1).count()
        aud.check("silver", obj, "ubigeo_con_mas_de_un_sec_ejec", observado=multi, esperado=0, tolerancia=0,
                  severidad="warn", detalle="se toma la entidad del año más reciente / mayor PIM")
        pred_ubi = pred.select("sec_ejec").distinct().withColumn("en_sismepre", F.lit(True))
        siaf_ubi = br_siaf.select("sec_ejec").withColumn("en_siaf", F.lit(True))
        dim = (ren_b.join(ent.select("ubigeo", "sec_ejec", "ejecutora_nombre", "categoria", "fuente_categoria",
                                     "n_sec_ejec_ubigeo", "en_entidades"),
                          "ubigeo", "full_outer")
               .join(pred_ubi, "sec_ejec", "left").join(siaf_ubi, "sec_ejec", "left"))
        dim = (dim.withColumn("en_renamu", F.coalesce("en_renamu", F.lit(False)))
               .withColumn("en_siaf", F.coalesce("en_siaf", F.lit(False)))
               .withColumn("en_sismepre", F.coalesce("en_sismepre", F.lit(False)))
               .withColumn("categoria", F.coalesce("categoria", F.lit("SIN")))
               .withColumn("fuente_categoria", F.coalesce("fuente_categoria", F.lit("SIN")))
               .withColumn("tipo_muni", F.coalesce("tipo_muni", F.lit("Sin dato")))
               .withColumn("cod_departamento", F.substring("ubigeo", 1, 2))
               .drop("en_entidades"))
        e["filas_out"] = guardar(dim, config.ruta("silver", "dim_municipalidad"), aud.run_id, coalesce=1)
        d = spark.read.parquet(config.ruta("silver", "dim_municipalidad"))
        aud.check("silver", obj, "ubigeo_unico", observado=d.groupBy("ubigeo").count().filter("count > 1").count(),
                  esperado=0, tolerancia=0, severidad="error")
        en_ren = d.filter("en_renamu")
        n_ren = en_ren.count()
        con_cat = en_ren.filter(F.col("categoria") != "SIN").count()
        aud.check("silver", obj, "renamu_con_categoria", observado=con_cat,
                  detalle=f"de {n_ren} municipalidades RENAMU (el documento del equipo decía 1.799; ver DECISIONES.md)")
        aud.check("silver", obj, "pct_renamu_con_categoria", observado=round(con_cat / n_ren, 4) if n_ren else None)
        aud.check("silver", obj, "suma_categorias_igual_total",
                  observado=sum(en_ren.filter(F.col("categoria") == k).count() for k in config.CATEGORIAS) + en_ren.filter(F.col("categoria") == "SIN").count(),
                  esperado=n_ren, tolerancia=0, severidad="error")
        aud.check("silver", obj, "renamu_sin_siaf", observado=en_ren.filter(~F.col("en_siaf")).count(),
                  detalle="municipalidades RENAMU sin entidad en el SIAF (puente por ubigeo)")
        for k in config.CATEGORIAS:
            aud.check("silver", obj, f"n_categoria_{k}", observado=en_ren.filter(F.col("categoria") == k).count())
        for r in en_ren.groupBy("fuente_categoria").count().collect():
            aud.check("silver", obj, f"categoria_desde_{r['fuente_categoria']}", observado=r["count"])


def run(spark, aud: Auditor, anios: list[int] | None = None, fuentes: list[str] | None = None) -> None:
    fuentes = fuentes or ["siaf", "renamu", "sismepre"]
    if "siaf" in fuentes:
        silver_siaf(spark, aud, anios)
    if "renamu" in fuentes:
        silver_renamu(spark, aud)
    if "sismepre" in fuentes:
        silver_sismepre(spark, aud)
    if set(fuentes) >= {"siaf", "renamu", "sismepre"}:
        silver_dim_municipalidad(spark, aud)
