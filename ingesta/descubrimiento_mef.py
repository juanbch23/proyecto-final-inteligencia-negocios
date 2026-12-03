"""Descubrimiento de archivos del MEF (SIAF y SISMEPRE) sondeando su servidor de archivos.

Por qué no se scrapea el HTML del portal del MEF: la página es una aplicación
JavaScript y su HTML llega sin enlaces (se comprobó: 0 enlaces .csv). Los botones
"Descargar" apuntan a https://fs.datosabiertos.mef.gob.pe/datastorefiles/<archivo>.
El job pregunta a ese servidor (petición HEAD, sin bajar nada) qué archivos existen:
  - SIAF: prueba cada año y cada variante de nombre (anual, Mensual, Diario).
    Así, cuando el MEF publique un año nuevo, el job lo encuentra solo.
  - SISMEPRE: prueba las 7 tablas del dataset.
"""
import configuracion_fuentes as cfg
from descarga_auditada import consultar_cabeceras

PAGINA_SIAF = "https://datosabiertos.mef.gob.pe/dataset/presupuesto-y-ejecucion-de-ingreso"
PAGINA_SISMEPRE = "https://datosabiertos.mef.gob.pe/dataset/seguimiento-de-la-meta-del-impuesto-predial"


def _sondear(fuente, nombre, pagina, log):
    url = cfg.SERVIDOR_ARCHIVOS_MEF + nombre
    existe, tamaño, modificado = consultar_cabeceras(url)
    if not existe:
        return None
    log(f"  -> {nombre}: {tamaño / 1e6:.0f} MB (servidor: {modificado})")
    return {"fuente": fuente, "archivo": nombre, "url": url, "metodo_obtencion": "sondeo_servidor",
            "pagina_origen": pagina, "bytes_servidor": tamaño, "ultima_modificacion_servidor": modificado}


def descubrir_archivos_siaf(log):
    log(f"  Sondeando años {cfg.AÑO_INICIO_SIAF}–{cfg.AÑO_FIN_SIAF} en {cfg.SERVIDOR_ARCHIVOS_MEF}")
    recursos = []
    for año in range(cfg.AÑO_INICIO_SIAF, cfg.AÑO_FIN_SIAF + 1):
        encontrados = [r for r in (_sondear("siaf", v.format(año=año), PAGINA_SIAF, log)
                                   for v in cfg.VARIANTES_ARCHIVO_SIAF) if r]
        # 2024 existe como "2024-Ingreso.csv" y como "2024-Ingreso-Mensual.csv" con el mismo
        # contenido: si el anual existe y la Mensual pesa igual, la Mensual se descarta.
        anual = next((r for r in encontrados if r["archivo"] == f"{año}-Ingreso.csv"), None)
        if anual:
            for r in encontrados:
                if r["archivo"].endswith("-Mensual.csv") and r["bytes_servidor"] == anual["bytes_servidor"]:
                    log(f"     (se omite {r['archivo']}: es copia de {anual['archivo']}, mismo tamaño)")
            encontrados = [r for r in encontrados
                           if not (r["archivo"].endswith("-Mensual.csv")
                                   and r["bytes_servidor"] == anual["bytes_servidor"])]
        if not encontrados:
            log(f"  -> {año}: no publicado")
        recursos += encontrados
    return recursos


def descubrir_archivos_sismepre(log):
    log(f"  Sondeando {len(cfg.TABLAS_SISMEPRE)} tablas en {cfg.SERVIDOR_ARCHIVOS_MEF}")
    recursos = []
    for tabla in cfg.TABLAS_SISMEPRE:
        r = _sondear("sismepre", f"{tabla}.csv", PAGINA_SISMEPRE, log)
        if r:
            recursos.append(r)
        else:  # se entrega igual, marcada, para que quede como ERROR en la auditoría
            log(f"  -> {tabla}.csv: NO ENCONTRADA en el servidor")
            recursos.append({"fuente": "sismepre", "archivo": f"{tabla}.csv",
                             "url": cfg.SERVIDOR_ARCHIVOS_MEF + f"{tabla}.csv",
                             "metodo_obtencion": "sondeo_servidor", "pagina_origen": PAGINA_SISMEPRE,
                             "no_encontrado": True})
    return recursos
