#!/bin/bash

cd "$(dirname "$0")/../.."

if [ ! -f ".venv/bin/activate" ]; then
    echo "Ambiente virtual nao encontrado. Crie com: python3 -m venv .venv"
    exit 1
fi

source .venv/bin/activate

echo "Iniciando somente o servidor web, sem qcluster."
python scripts/server/run_server.py
