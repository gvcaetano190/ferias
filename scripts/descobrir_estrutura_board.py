#!/usr/bin/env python3
"""
Script para listar workflows, colunas e lanes de um board Kanbanize.
Uso:
  python scripts/descobrir_estrutura_board.py --board-id 123
"""

import os
import sys
import argparse
from pathlib import Path

# Adiciona a raiz do projeto ao PYTHONPATH para importar o app
sys.path.insert(0, str(Path(__file__).parent.parent))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")
import django
django.setup()

from apps.core.models import OperationalSettings
from apps.kanbanize.client import KanbanizeAPI

def main():
    parser = argparse.ArgumentParser(description="Descobrir estrutura de um Board do Kanbanize")
    parser.add_argument("--board-id", type=int, required=True, help="ID do Board")
    args = parser.parse_args()

    settings = OperationalSettings.get_solo()
    base_url = settings.kanbanize_base_url
    api_key = settings.kanbanize_api_key

    if not base_url or not api_key:
        print("Erro: URL ou API Key do Kanbanize não configuradas no OperationalSettings (Admin).")
        sys.exit(1)

    api = KanbanizeAPI(base_url, api_key)
    
    print(f"Buscando estrutura para o Board ID: {args.board_id}...")
    res = api.descobrir_estrutura_board(args.board_id)

    if not res.get("sucesso"):
        print(f"Erro ao buscar estrutura: {res.get('mensagem')}")
        sys.exit(1)

    dados = res.get("dados", {})
    
    print("\n=== Workflows ===")
    for w in dados.get("workflows", []):
        print(f"{w.get('name')} -> {w.get('workflow_id')}")

    print("\n=== Colunas ===")
    for c in dados.get("colunas", []):
        print(f"{c.get('name')} -> {c.get('column_id')}")

    print("\n=== Lanes / Swimlanes ===")
    lanes = dados.get("lanes", [])
    if lanes:
        for l in lanes:
            print(f"{l.get('name')} -> {l.get('lane_id')}")
    else:
        print("Nenhuma lane encontrada ou configurada.")

if __name__ == "__main__":
    main()
