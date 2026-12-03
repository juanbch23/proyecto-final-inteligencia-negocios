"""Descarga controlada de archivos + tabla de auditoría de carga.

Cada archivo que pasa por el job deja una fila en data/audit/ingesta/auditoria_carga.csv
con: qué se bajó, de dónde, cómo se descubrió, cuánto pesa, cuántas filas trae,
cuánto demoró, su huella sha256 y el estado final.
"""
import csv
import hashlib
import os
import ssl
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime

import configuracion_fuentes as cfg

# TLS siempre verificado. Se agregan los intermedios de Sectigo que el servidor del INEI no envía
# (Windows los descarga solo; OpenSSL dentro de Docker no). Ver certificados_intermedios.pem.
_CONTEXTO_TLS = ssl.create_default_context()
_INTERMEDIOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "certificados_intermedios.pem")
if os.path.exists(_INTERMEDIOS):
    _CONTEXTO_TLS.load_verify_locations(_INTERMEDIOS)
urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=_CONTEXTO_TLS)))

COLUMNAS_AUDITORIA_CARGA = [
    "id_ejecucion", "fecha_hora", "fuente", "archivo", "metodo_obtencion", "pagina_origen",
    "url", "estado", "bytes", "filas", "segundos", "mb_por_segundo", "sha256",
    "ultima_modificacion_servidor", "detalle",
]
# Estados posibles:
#   DESCARGADO        archivo nuevo, bajado completo
#   ACTUALIZADO       ya existía pero el servidor tiene otra versión (otro tamaño) -> se reemplazó
#   SIN_CAMBIOS       ya existía con el mismo tamaño que el servidor -> no se volvió a bajar
#   MANUAL_VERIFICADO fuente manual presente en data/raw
#   MANUAL_FALTANTE   fuente manual que no está en data/raw
#   ERROR             falló la descarga (el detalle dice por qué)


# --- Consultas al servidor ----------------------------------------------------
def consultar_cabeceras(url):
    """Pide solo las cabeceras (HEAD). Devuelve (existe, bytes, ultima_modificacion)."""
    pedido = urllib.request.Request(url, method="HEAD", headers=cfg.CABECERAS_HTTP)
    try:
        with urllib.request.urlopen(pedido, timeout=cfg.SEGUNDOS_ESPERA_MAXIMA) as resp:
            return True, int(resp.headers.get("Content-Length") or -1), resp.headers.get("Last-Modified", "")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False, -1, ""
        raise


def leer_pagina(url):
    """Descarga el HTML de una página (para el scraping)."""
    pedido = urllib.request.Request(url, headers=cfg.CABECERAS_HTTP)
    with urllib.request.urlopen(pedido, timeout=cfg.SEGUNDOS_ESPERA_MAXIMA) as resp:
        return resp.read().decode(resp.headers.get_content_charset() or "utf-8", errors="replace")


# --- Medidas del archivo ------------------------------------------------------
def contar_filas(ruta):
    """Filas de datos (sin encabezado). Para un .zip cuenta los CSV que trae dentro."""
    def contar_en(flujo):
        saltos = 0
        for bloque in iter(lambda: flujo.read(1 << 24), b""):
            saltos += bloque.count(b"\n")
        return max(saltos - 1, 0)

    if ruta.lower().endswith(".csv"):
        with open(ruta, "rb") as f:
            return contar_en(f)
    if ruta.lower().endswith(".zip"):
        total = 0
        with zipfile.ZipFile(ruta) as z:
            for miembro in z.namelist():
                if miembro.lower().endswith(".csv"):
                    with z.open(miembro) as f:
                        total += contar_en(f)
        return total
    return ""  # PDF u otros: no aplica


def calcular_sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 24), b""):
            h.update(bloque)
    return h.hexdigest()


# --- Tabla de auditoría -------------------------------------------------------
def registrar_en_auditoria(fila):
    os.makedirs(cfg.CARPETA_AUDITORIA, exist_ok=True)
    es_nuevo = not os.path.exists(cfg.ARCHIVO_AUDITORIA_CARGA)
    with open(cfg.ARCHIVO_AUDITORIA_CARGA, "a", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUMNAS_AUDITORIA_CARGA)
        if es_nuevo:
            escritor.writeheader()
        escritor.writerow({c: fila.get(c, "") for c in COLUMNAS_AUDITORIA_CARGA})


def ultima_medicion_conocida():
    """Lee la auditoría anterior: archivo -> (bytes, filas, sha256) del último registro válido.
    Sirve para no volver a contar filas de archivos que no cambiaron."""
    conocidos = {}
    if os.path.exists(cfg.ARCHIVO_AUDITORIA_CARGA):
        with open(cfg.ARCHIVO_AUDITORIA_CARGA, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["estado"] in ("DESCARGADO", "ACTUALIZADO", "SIN_CAMBIOS") and r["sha256"]:
                    conocidos[(r["fuente"], r["archivo"])] = (r["bytes"], r["filas"], r["sha256"])
    return conocidos


# --- Descarga controlada ------------------------------------------------------
def descargar_archivo(id_ejecucion, recurso, log):
    """Baja un recurso descubierto y lo registra en la auditoría.

    recurso = dict con: fuente, archivo, url, metodo_obtencion, pagina_origen,
                        bytes_servidor, ultima_modificacion_servidor
    """
    carpeta = os.path.join(cfg.CARPETA_DESTINO, recurso["fuente"])
    os.makedirs(carpeta, exist_ok=True)
    destino = os.path.join(carpeta, recurso["archivo"])
    base = {k: recurso.get(k, "") for k in ("fuente", "archivo", "url", "metodo_obtencion",
                                             "pagina_origen", "ultima_modificacion_servidor")}
    base["id_ejecucion"] = id_ejecucion
    inicio = time.time()
    tam_servidor = recurso.get("bytes_servidor", -1)

    # 1) ¿Ya lo tenemos igual? -> no se baja de nuevo
    if os.path.exists(destino) and tam_servidor > 0 and os.path.getsize(destino) == tam_servidor:
        previo = ultima_medicion_conocida().get((recurso["fuente"], recurso["archivo"]))
        if previo and previo[0] == str(tam_servidor):
            filas, sha = previo[1], previo[2]
        else:  # primera vez que se audita: se mide el archivo local
            filas, sha = contar_filas(destino), calcular_sha256(destino)
        log(f"  [=] {recurso['archivo']}: sin cambios ({tam_servidor / 1e6:.0f} MB, {filas} filas)")
        registrar_en_auditoria({**base, "fecha_hora": ahora(), "estado": "SIN_CAMBIOS",
                                "bytes": tam_servidor, "filas": filas,
                                "segundos": round(time.time() - inicio, 1), "sha256": sha})
        return "SIN_CAMBIOS"

    estado = "ACTUALIZADO" if os.path.exists(destino) else "DESCARGADO"
    temporal = destino + ".part"
    ultimo_error = ""
    for intento in range(1, cfg.REINTENTOS_DESCARGA + 1):
        try:
            h = hashlib.sha256()
            pedido = urllib.request.Request(recurso["url"], headers=cfg.CABECERAS_HTTP)
            with urllib.request.urlopen(pedido, timeout=cfg.SEGUNDOS_ESPERA_MAXIMA) as resp, \
                    open(temporal, "wb") as salida:
                for bloque in iter(lambda: resp.read(1 << 20), b""):
                    salida.write(bloque)
                    h.update(bloque)
            bajados = os.path.getsize(temporal)
            if tam_servidor > 0 and bajados != tam_servidor:
                raise IOError(f"descarga incompleta: {bajados} de {tam_servidor} bytes")
            os.replace(temporal, destino)          # recién aquí reemplaza al archivo anterior
            segundos = round(time.time() - inicio, 1)
            filas = contar_filas(destino)
            log(f"  [OK] {recurso['archivo']}: {estado.lower()} {bajados / 1e6:.0f} MB, "
                f"{filas} filas, {segundos} s")
            registrar_en_auditoria({**base, "fecha_hora": ahora(), "estado": estado,
                                    "bytes": bajados, "filas": filas, "segundos": segundos,
                                    "mb_por_segundo": round(bajados / 1e6 / max(segundos, 0.1), 2),
                                    "sha256": h.hexdigest(),
                                    "detalle": f"intento {intento}" if intento > 1 else ""})
            return estado
        except Exception as e:  # noqa: BLE001 - se audita cualquier falla
            ultimo_error = str(e)[:300]
            log(f"  [!] {recurso['archivo']}: intento {intento} falló ({ultimo_error})")
            if os.path.exists(temporal):
                os.remove(temporal)
            time.sleep(5 * intento)

    registrar_en_auditoria({**base, "fecha_hora": ahora(), "estado": "ERROR",
                            "segundos": round(time.time() - inicio, 1), "detalle": ultimo_error})
    return "ERROR"


def verificar_fuente_manual(id_ejecucion, manual, log):
    """Las fuentes sin link público no se descargan: se comprueba que estén y se auditan."""
    ruta = os.path.join(cfg.CARPETA_DESTINO, manual["fuente"], manual["archivo"])
    base = {"id_ejecucion": id_ejecucion, "fecha_hora": ahora(), "fuente": manual["fuente"],
            "archivo": manual["archivo"], "metodo_obtencion": "manual", "detalle": manual["origen"]}
    if os.path.exists(ruta):
        filas = contar_filas(ruta)
        log(f"  [M] {manual['archivo']}: presente ({filas} filas)")
        registrar_en_auditoria({**base, "estado": "MANUAL_VERIFICADO", "bytes": os.path.getsize(ruta),
                                "filas": filas, "sha256": calcular_sha256(ruta)})
        return "MANUAL_VERIFICADO"
    log(f"  [M] {manual['archivo']}: FALTA en {os.path.dirname(ruta)}")
    registrar_en_auditoria({**base, "estado": "MANUAL_FALTANTE"})
    return "MANUAL_FALTANTE"


def ahora():
    return datetime.now().isoformat(timespec="seconds")
