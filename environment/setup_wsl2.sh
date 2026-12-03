#!/usr/bin/env bash
# Prepara Ubuntu (WSL2): Java 17 + entorno virtual + dependencias + kernel de Jupyter.
set -euo pipefail
sudo apt-get update
sudo apt-get install -y openjdk-17-jdk-headless python3-venv python3-pip rsync
cd "$(dirname "$0")/.."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
python -m ipykernel install --user --name recaudacion --display-name "Python (recaudacion)"
echo "Listo. Activa con: source .venv/bin/activate  y abre: jupyter lab"
