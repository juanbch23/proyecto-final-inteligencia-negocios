"""Scraping de la página del RENAMU en el Portal Nacional de Datos Abiertos.

Pasos:
  1. Descarga el HTML de la página del dataset.
  2. Recorre todas las etiquetas <a href="..."> (parser HTML de la librería estándar).
  3. Se queda con los enlaces del INEI que son la base de datos (.zip) y el diccionario (.pdf).
  4. Pregunta al servidor el tamaño de cada archivo y los entrega al job para descargarlos.
"""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

import configuracion_fuentes as cfg
from descarga_auditada import consultar_cabeceras, leer_pagina


class ExtractorDeEnlaces(HTMLParser):
    """Junta todos los href de las etiquetas <a> de una página."""

    def __init__(self, url_base):
        super().__init__()
        self.url_base = url_base
        self.enlaces = []

    def handle_starttag(self, etiqueta, atributos):
        if etiqueta == "a":
            href = dict(atributos).get("href")
            if href:
                self.enlaces.append(urljoin(self.url_base, href))


def clasificar_enlace(url):
    """Decide si un enlace es la base del RENAMU o su diccionario. Devuelve el nombre local."""
    año = re.search(r"/(20\d\d)", url)
    año = año.group(1) if año else "sin_anio"
    if re.search(r"/RENAMU/DATA/.+\.zip$", url, re.I):
        return f"RENAMU_{año}.zip"
    if re.search(r"/RENAMU/DICCIONARIO/.+\.pdf$", url, re.I):
        return f"RENAMU_{año}_Diccionario.pdf"
    return None


def descubrir_archivos_renamu(log):
    log(f"  Leyendo página: {cfg.PAGINA_RENAMU}")
    html = leer_pagina(cfg.PAGINA_RENAMU)
    extractor = ExtractorDeEnlaces(cfg.PAGINA_RENAMU)
    extractor.feed(html)
    log(f"  Enlaces encontrados en la página: {len(extractor.enlaces)}")

    recursos, vistos = [], set()
    for url in extractor.enlaces:
        nombre = clasificar_enlace(url)
        if not nombre or url in vistos:
            continue
        vistos.add(url)
        existe, tamaño, modificado = consultar_cabeceras(url)
        log(f"  -> {nombre}: {url} ({'existe' if existe else 'NO EXISTE'}, {tamaño / 1e6:.1f} MB)")
        if existe:
            recursos.append({"fuente": "renamu", "archivo": nombre, "url": url,
                             "metodo_obtencion": "scraping_html", "pagina_origen": cfg.PAGINA_RENAMU,
                             "bytes_servidor": tamaño, "ultima_modificacion_servidor": modificado})
    if not recursos:
        raise RuntimeError("El scraping no encontró enlaces del RENAMU: ¿cambió la página?")
    return recursos
