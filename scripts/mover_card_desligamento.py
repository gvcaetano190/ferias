#!/usr/bin/env python3
"""
Script para mover cards no board Kanbanize configurado no Admin.
Uso:
  python scripts/mover_card_desligamento.py --card-id 73931 --workflow "Desligamento" --column "Done" --yes
  ou
  python scripts/mover_card_desligamento.py --search "PRINT715" --workflow "Desligamento" --column "Done"
"""

import os
import sys
import argparse
from pathlib import Path

# Adiciona a raiz do projeto ao PYTHONPATH
sys.path.insert(0, str(Path(__file__).parent.parent))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")
import django
django.setup()

from apps.core.models import OperationalSettings
from apps.kanbanize.client import KanbanizeAPI
from apps.kanbanize.services import KanbanizeBoardStructureService


def main():
    parser = argparse.ArgumentParser(description="Mover card no Kanbanize")

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--card-id", type=int, help="ID exato do card")
    group.add_argument("--search", type=str, help="Termo de busca no titulo do card")

    parser.add_argument("--workflow", type=str, help="Nome do Workflow de destino")
    parser.add_argument("--column", type=str, help="Nome da Coluna de destino")
    parser.add_argument("--lane", type=str, help="Nome da Lane de destino (opcional)")
    parser.add_argument("--yes", action="store_true", help="Pular confirmacao")

    args = parser.parse_args()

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

    card = None
    if args.card_id:
        res = api.buscar_detalhe_unico(args.card_id)
        if res.get("sucesso"):
            card = res["dados"]
    elif args.search:
        print(f"Buscando card por termo '{args.search}' no board configurado {board_id}...")
        res = api.buscar_card_por_texto(args.search, board_ids=[board_id])
        if res.get("sucesso") and res.get("dados"):
            cards = res["dados"]
            if len(cards) == 1:
                card = cards[0]
            else:
                print(
                    f"Foram encontrados {len(cards)} cards com o termo '{args.search}'. "
                    "Seja mais especifico ou use --card-id."
                )
                for item in cards:
                    print(f" - [{item.get('card_id')}] {item.get('title')}")
                sys.exit(1)

    if not card:
        print("Card nao encontrado.")
        sys.exit(1)

    card_id = card.get("card_id")
    print(f"\nCard encontrado: [{card_id}] {card.get('title')}")
    print(
        f"Posicao atual: Board {card.get('board_id')} | "
        f"Workflow {card.get('workflow_id')} | Coluna {card.get('column_id')}"
    )

    if not args.workflow and not args.column and not args.lane:
        print("\nNenhum destino (workflow, column ou lane) foi especificado. Nada a fazer.")
        sys.exit(0)

    print("\nDestino desejado:")
    if args.workflow:
        print(f" - Workflow: {args.workflow}")
    if args.column:
        print(f" - Coluna: {args.column}")
    if args.lane:
        print(f" - Lane: {args.lane}")

    if card.get("board_id") and str(card.get("board_id")) != str(board_id):
        print(
            f"Erro: o card encontrado pertence ao board {card.get('board_id')}, "
            f"mas o board permitido no Admin e {board_id}."
        )
        sys.exit(1)

    resolved_ids = structure_service.resolve_ids(
        board_id=board_id,
        workflow_name=args.workflow,
        column_name=args.column,
        lane_name=args.lane,
    )

    missing_cache = (
        (args.workflow and not resolved_ids["workflow_id"])
        or (args.column and not resolved_ids["column_id"])
        or (args.lane and not resolved_ids["lane_id"])
    )

    if missing_cache:
        print("\nEstrutura nao encontrada no cache local. Sincronizando board no banco...")
        sync_res = api.descobrir_estrutura_board(board_id)
        if not sync_res.get("sucesso"):
            print(f"Erro ao sincronizar estrutura do board: {sync_res.get('mensagem')}")
            sys.exit(1)
        structure_service.sync_board_structure(board_id, sync_res.get("dados", {}))
        resolved_ids = structure_service.resolve_ids(
            board_id=board_id,
            workflow_name=args.workflow,
            column_name=args.column,
            lane_name=args.lane,
        )

    if args.workflow and not resolved_ids["workflow_id"]:
        print(f"Erro: workflow '{args.workflow}' nao encontrado no board salvo no banco.")
        sys.exit(1)
    if args.column and not resolved_ids["column_id"]:
        print(f"Erro: coluna '{args.column}' nao encontrada no board salvo no banco.")
        sys.exit(1)
    if args.lane and not resolved_ids["lane_id"]:
        print(f"Erro: lane '{args.lane}' nao encontrada no board salvo no banco.")
        sys.exit(1)

    if not args.yes:
        confirma = input("\nDeseja mover o card? (s/N): ")
        if confirma.lower() != "s":
            print("Operacao cancelada.")
            sys.exit(0)

    print("\nMovendo card...")
    res_move = api.mover_card(
        card_id=card_id,
        board_id=board_id,
        workflow_id=resolved_ids["workflow_id"],
        column_id=resolved_ids["column_id"],
        lane_id=resolved_ids["lane_id"],
    )

    if res_move.get("sucesso"):
        print("Card movido com sucesso.")
    else:
        print(f"Erro ao mover card: {res_move.get('mensagem')}")


if __name__ == "__main__":
    main()
