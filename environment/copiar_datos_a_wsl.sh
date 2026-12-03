#!/usr/bin/env bash
# Copia tus carpetas de datos desde Windows al disco de Linux (leer desde /mnt/c es MUCHO más lento para Spark).
# Uso: ./environment/copiar_datos_a_wsl.sh "/mnt/c/Users/<usuario>/Documentos/DEV/GIT/UNIVERSIDAD/INTELIGENCIA-NEGOCIOS/FINAL"
set -euo pipefail
ORIGEN="${1:?Indica la carpeta FINAL que contiene dataSIAF, dataREANMU y dataSISMEPRE}"
DESTINO="$(cd "$(dirname "$0")/.." && pwd)/data/raw"
mkdir -p "$DESTINO"
for d in dataSIAF dataREANMU dataSISMEPRE; do
  rsync -ah --info=progress2 "$ORIGEN/$d" "$DESTINO/"
done
ls -la "$DESTINO"
