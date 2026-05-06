#!/usr/bin/env python3
"""
Script para listar workflows, colunas e lanes do board Kanbanize configurado no Admin.
Uso:
  python scripts/descobrir_estrutura_board.py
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
from apps.kanbanize.services import KanbanizeBoardStructureService


def main():
    argparse.ArgumentParser(
        description="Descobrir estrutura do board Kanbanize configurado no Admin"
    ).parse_args()

    settings = OperationalSettings.get_solo()
    base_url = settings.kanbanize_base_url
    api_key = settings.kanbanize_api_key
    board_id = settings.kanbanize_board_id

    if not base_url or not api_key:
        print("Erro: URL ou API Key do Kanbanize nao configuradas no OperationalSettings (Admin).")
        sys.exit(1)
    if not board_id:
        print("Erro: ID do board Kanbanize nao configurado no OperationalSettings (Admin).")
        sys.exit(1)

    api = KanbanizeAPI(base_url, api_key)
    structure_service = KanbanizeBoardStructureService()

    print(f"Buscando estrutura para o board configurado no Admin: {board_id}...")
    res = api.descobrir_estrutura_board(board_id)

    if not res.get("sucesso"):
        print(f"Erro ao buscar estrutura: {res.get('mensagem')}")
        sys.exit(1)

    dados = res.get("dados", {})
    sync_counts = structure_service.sync_board_structure(board_id, dados)

    print(
        "Estrutura sincronizada no banco: "
        f"{sync_counts['workflows']} workflows, "
        f"{sync_counts['colunas']} colunas, "
        f"{sync_counts['lanes']} lanes."
    )

    print("\n=== Workflows ===")
    for workflow in dados.get("workflows", []):
        print(f"{workflow.get('name')} -> {workflow.get('workflow_id')}")

    print("\n=== Colunas ===")
    for coluna in dados.get("colunas", []):
        print(f"{coluna.get('name')} -> {coluna.get('column_id')}")

    print("\n=== Lanes / Swimlanes ===")
    lanes = dados.get("lanes", [])
    if lanes:
        for lane in lanes:
            print(f"{lane.get('name')} -> {lane.get('lane_id')}")
    else:
        print("Nenhuma lane encontrada ou configurada.")


if __name__ == "__main__":
    main()
