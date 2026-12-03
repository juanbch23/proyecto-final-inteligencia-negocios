"""Configuración del job de ingesta: primer paso de la capa bronce (data/raw = archivos tal cual).

Aquí se define DE DÓNDE se obtiene cada fuente y CÓMO se descubren sus archivos.
Si cambia una página o un patrón de nombres, solo se toca este archivo.
"""
import os
from datetime import date

# --- Rutas del proyecto -------------------------------------------------------
CARPETA_INGESTA = os.path.dirname(os.path.abspath(__file__))
CARPETA_PROYECTO = os.path.dirname(CARPETA_INGESTA)
# Capa bronce en dos pasos: 1) este job baja los archivos TAL CUAL a data/raw/<fuente>/;
# 2) src/recaudacion/bronze.py los pasa a Parquet (data/bronze) con columnas de linaje.
# La auditoría de descargas queda en data/audit/ingesta/.
CARPETA_DESTINO = os.path.join(CARPETA_PROYECTO, "data", "raw")
CARPETA_AUDITORIA = os.path.join(CARPETA_PROYECTO, "data", "audit", "ingesta")
CARPETA_LOGS = os.path.join(CARPETA_AUDITORIA, "logs")
ARCHIVO_AUDITORIA_CARGA = os.path.join(CARPETA_AUDITORIA, "auditoria_carga.csv")
ARCHIVO_AUDITORIA_EJECUCIONES = os.path.join(CARPETA_AUDITORIA, "auditoria_ejecuciones.csv")

# --- Parámetros de red --------------------------------------------------------
CABECERAS_HTTP = {"User-Agent": "Mozilla/5.0 (job ingesta academica - examen BI)"}
SEGUNDOS_ESPERA_MAXIMA = 120
REINTENTOS_DESCARGA = 3

# --- Servidor de archivos del MEF ---------------------------------------------
# El portal https://datosabiertos.mef.gob.pe es una aplicación JavaScript: su HTML
# no trae los links de descarga (los pide después a una API interna). Por eso, para
# el MEF, el job descubre los archivos SONDEANDO el servidor de archivos público
# donde apuntan los botones "Descargar" del portal.
SERVIDOR_ARCHIVOS_MEF = "https://fs.datosabiertos.mef.gob.pe/datastorefiles/"

# SIAF – Presupuesto y ejecución de ingreso
# Página: https://datosabiertos.mef.gob.pe/dataset/presupuesto-y-ejecucion-de-ingreso
# El profesor pidió el histórico 2009–2026 (video 1 [00:58:55], video 2 [01:14:26]).
# Ojo: el servidor también tiene 2005–2008; bajar AÑO_INICIO_SIAF si se quieren.
AÑO_INICIO_SIAF = 2009
AÑO_FIN_SIAF = date.today().year + 1          # se prueba un año más por si ya publicaron
# Variantes de nombre que usa el MEF por año (hasta 2024 anual; desde 2024 Mensual/Diario)
VARIANTES_ARCHIVO_SIAF = ["{año}-Ingreso.csv", "{año}-Ingreso-Mensual.csv", "{año}-Ingreso-Diario.csv"]

# SISMEPRE – Seguimiento de la meta del impuesto predial
# Página: https://datosabiertos.mef.gob.pe/dataset/seguimiento-de-la-meta-del-impuesto-predial
# Son las 7 tablas (recursos) que publica ese dataset.
TABLAS_SISMEPRE = [
    "rentas_esat_estadistica_atm",   # estadística predial por municipalidad (tabla principal)
    "rentas_entidad_estado",         # categoría A–G (CLASIFICACION) por municipalidad y año
    "rentas_respuestas",             # respuestas al cuestionario
    "rentas_preguntas",              # catálogo de preguntas (sirve de diccionario)
    "rentas_formulario",             # catálogo de formularios
    "rentas_estadistica",            # años estadísticos por formulario
    "rentas_ano_aplicacion",         # años de aplicación de la meta
]

# --- RENAMU (INEI) por SCRAPING del Portal Nacional de Datos Abiertos -----------
# Esta página sí trae los links en su HTML: el job la lee y extrae los enlaces.
PAGINA_RENAMU = ("https://www.datosabiertos.gob.pe/dataset/"
                 "registro-nacional-de-municipalidades-renamu-2022-instituto-nacional-de-estad%C3%ADstica-e")

# --- Fuentes manuales (no tienen link público): el job solo verifica que estén ----
FUENTES_MANUALES = [
    {"fuente": "siaf", "archivo": "Ingreso_Recaudado_Diccionario.csv",
     "origen": "Descargado a mano desde el portal MEF (sin link público directo)"},
    {"fuente": "categorias", "archivo": "CategoriasMunicipalidades.csv",
     "origen": "Entregado por el profesor (trae errores a propósito)"},
]
