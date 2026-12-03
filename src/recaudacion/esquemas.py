"""Columnas esperadas por fuente. Nombres canónicos -> alias aceptados (sin distinguir mayúsculas).

Si tus archivos reales usan otro nombre para alguna columna, agrégalo como alias aquí:
es el único lugar que hay que tocar. El notebook 00_inspeccion_fuentes lista lo que falta.
"""

# requeridas: sin ellas la tabla no se puede procesar; opcionales: se usan si existen.
SIAF = {
    "requeridas": {
        "nivel_gobierno": ["NIVEL_GOBIERNO"],
        "sec_ejec": ["SEC_EJEC"],
        "ejecutora_nombre": ["EJECUTORA_NOMBRE"],
        "dep": ["DEPARTAMENTO_EJECUTORA"],
        "prov": ["PROVINCIA_EJECUTORA"],
        "dist": ["DISTRITO_EJECUTORA"],
        "generica": ["GENERICA"],
        "mes_doc": ["MES_DOC"],
        "pia": ["MONTO_PIA"],
        "pim": ["MONTO_PIM"],
        "recaudado": ["MONTO_RECAUDADO"],
    },
    "opcionales": {
        "ano_doc": ["ANO_DOC"],
        "subgenerica_nombre": ["SUBGENERICA_NOMBRE"],
        "subgenerica_det_nombre": ["SUBGENERICA_DET_NOMBRE"],
        "especifica_nombre": ["ESPECIFICA_NOMBRE"],
        "especifica_det_nombre": ["ESPECIFICA_DET_NOMBRE"],
    },
}

RENAMU = {
    "requeridas": {
        "ubigeo": ["UBIGEO"], "tipomuni": ["TIPOMUNI"],
        "c96": ["C96"], "c96_1": ["C96_1"], "c96_1_1": ["C96_1_1"], "c96_2": ["C96_2"],
        "c96_3": ["C96_3"], "c96_4": ["C96_4"],
        "c97": ["C97"], "c97_1": ["C97_1"], "c97_1_1": ["C97_1_1"], "c97_2": ["C97_2"], "c97_3": ["C97_3"],
        "p16_5": ["P16_5"], "p17_7": ["P17_7"], "p31_3": ["P31_3"],
        "p32": ["P32"], "p32_1_t": ["P32_1_T"], "p33a": ["P33A"],
    },
    "opcionales": {
        "c96_1_1_1": ["C96_1_1_1"], "c96_4_1": ["C96_4_1"], "c96_4_2": ["C96_4_2"],
        "c96_3_1": ["C96_3_1"], "c96_3_2": ["C96_3_2"], "c96_3_3": ["C96_3_3"],
        "c96_3_4": ["C96_3_4"], "c96_3_5": ["C96_3_5"],
        "c97_1_2": ["C97_1_2"], "c97_1_3": ["C97_1_3"], "c97_1_4": ["C97_1_4"], "c97_1_5": ["C97_1_5"],
        "c97_2_2_3": ["C97_2_2_3"],
        **{f"c97_2_2_3_{k}": [f"C97_2_2_3_{k}"] for k in range(1, 12)},
        "p16_4": ["P16_4"], "idmunici": ["IDMUNICI"],
        "departamento": ["DEPARTAMENTO", "NOMBDEP"], "provincia": ["PROVINCIA", "NOMBPROV"],
        "distrito": ["DISTRITO", "NOMBDIST"], "municipalidad": ["MUNICIPALIDAD", "NOMBMUNI"],
    },
}

SISMEPRE = {
    "rentas_entidad_estado": {
        "requeridas": {"sec_ejec": ["SEC_EJEC"], "ano_aplicacion": ["ANO_APLICACION"],
                       "clasificacion": ["CLASIFICACION"]},
        "opcionales": {"periodo": ["PERIODO"], "estado": ["ESTADO"], "tipo_meta": ["TIPO_META"]},
    },
    "rentas_esat_estadistica_atm": {
        "requeridas": {"sec_ejec": ["SEC_EJEC"], "ano_aplicacion": ["ANO_APLICACION"],
                       "periodo": ["PERIODO"], "formulario_id": ["FORMULARIO_ID"],
                       "ano_estadistica": ["ANO_ESTADISTICA"], "mes_estadistica": ["MES_ESTADISTICA"]},
        "opcionales": {
            "ubigeo": ["UBIGEO"],
            "emision": ["MON_EMISIONPREDIAL_AFECTO"],
            "rec_act_ord": ["MON_RECAUDACTUAL_ORDIN"], "rec_act_coa": ["MON_RECAUDACTUAL_COAC"],
            "rec_ant_ord": ["MON_RECAUDANTER_ORDI"], "rec_ant_coa": ["MON_RECAUDANTER_COAC"],
        },
    },
    "rentas_formulario": {
        "requeridas": {"ano_aplicacion": ["ANO_APLICACION"], "periodo": ["PERIODO"],
                       "formulario_id": ["FORMULARIO_ID"], "abreviatura": ["ABREVIATURA"]},
        "opcionales": {"titulo": ["TITULO"]},
    },
    "rentas_preguntas": {
        "requeridas": {"pregunta_id": ["PREGUNTA_ID"]},
        "opcionales": {"ano_aplicacion": ["ANO_APLICACION"], "periodo": ["PERIODO"],
                       "formulario_id": ["FORMULARIO_ID"], "descripcion": ["DESCRIPCION"],
                       "tipo_cuestionario_id": ["TIPO_CUESTIONARIO_ID"]},
    },
    "rentas_respuestas": {
        "requeridas": {"sec_ejec": ["SEC_EJEC"], "pregunta_id": ["PREGUNTA_ID"],
                       "respuesta_texto": ["RESPUESTA_TEXTO"], "ano_aplicacion": ["ANO_APLICACION"]},
        "opcionales": {"periodo": ["PERIODO"], "formulario_id": ["FORMULARIO_ID"]},
    },
}

# Archivos de SISMEPRE (nombre sin .csv) y si necesitan lectura multilínea (texto con saltos/HTML).
SISMEPRE_ARCHIVOS = {
    "rentas_entidad_estado": {"multilinea": False},
    "rentas_esat_estadistica_atm": {"multilinea": False},
    "rentas_formulario": {"multilinea": True},
    "rentas_preguntas": {"multilinea": True},
    "rentas_respuestas": {"multilinea": True},
}


def resolver(columnas: list[str], spec: dict) -> tuple[dict, list[str], list[str]]:
    """Mapea canónico -> nombre real. Devuelve (mapa, faltantes_requeridas, faltantes_opcionales)."""
    idx = {c.strip().upper(): c for c in columnas}
    mapa, f_req, f_opc = {}, [], []
    for grupo, faltantes in (("requeridas", f_req), ("opcionales", f_opc)):
        for canon, alias in spec.get(grupo, {}).items():
            real = next((idx[a.upper()] for a in alias if a.upper() in idx), None)
            if real is None:
                faltantes.append(canon)
            else:
                mapa[canon] = real
    return mapa, f_req, f_opc
