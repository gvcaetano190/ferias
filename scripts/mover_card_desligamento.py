#!/usr/bin/env python3
"""
Script para mover cards (focado em "Desligamento").
Uso:
  python scripts/mover_card_desligamento.py --board-id 123 --card-id 73931 --workflow "Desligamento" --column "Done" --yes
  ou
  python scripts/mover_card_desligamento.py --board-id 123 --search "PRINT715" --workflow "Desligamento" --column "Done"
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

def main():
    parser = argparse.ArgumentParser(description="Mover card no Kanbanize")
    parser.add_argument("--board-id", type=int, required=True, help="ID do Board")
    
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--card-id", type=int, help="ID exato do card")
    group.add_argument("--search", type=str, help="Termo de busca (ex: Título do card ou parte dele)")
    
    parser.add_argument("--workflow", type=str, help="Nome do Workflow de destino")
    parser.add_argument("--column", type=str, help="Nome da Coluna de destino")
    parser.add_argument("--lane", type=str, help="Nome da Lane de destino (opcional)")
    parser.add_argument("--yes", action="store_true", help="Pular confirmação")
    
    args = parser.parse_args()

    settings = OperationalSettings.get_solo()
    base_url = settings.kanbanize_base_url
    api_key = settings.kanbanize_api_key

    if not base_url or not api_key:
        print("Erro: URL ou API Key do Kanbanize não configuradas no OperationalSettings (Admin).")
        sys.exit(1)

    api = KanbanizeAPI(base_url, api_key)
    
    card = None
    if args.card_id:
        res = api.buscar_detalhe_unico(args.card_id)
        if res.get("sucesso"):
            card = res["dados"]
    elif args.search:
        print(f"Buscando card por termo '{args.search}' no board {args.board_id}...")
        res = api.buscar_card_por_texto(args.search, board_ids=[args.board_id])
        if res.get("sucesso") and res.get("dados"):
            cards = res["dados"]
            if len(cards) == 1:
                card = cards[0]
            else:
                print(f"Foram encontrados {len(cards)} cards com o termo '{args.search}'. Por favor, seja mais específico ou use --card-id.")
                for c in cards:
                    print(f" - [{c.get('card_id')}] {c.get('title')}")
                sys.exit(1)

    if not card:
        print("Card não encontrado.")
        sys.exit(1)

    card_id = card.get("card_id")
    print(f"\nCard Encontrado: [{card_id}] {card.get('title')}")
    print(f"Posição Atual: Board {card.get('board_id')} | Workflow {card.get('workflow_id')} | Coluna {card.get('column_id')}")

    if not args.workflow and not args.column and not args.lane:
        print("\nNenhum destino (workflow, column ou lane) foi especificado. Nada a fazer.")
        sys.exit(0)

    print(f"\nDestino Desejado:")
    if args.workflow: print(f" - Workflow: {args.workflow}")
    if args.column: print(f" - Coluna: {args.column}")
    if args.lane: print(f" - Lane: {args.lane}")

    if not args.yes:
        confirma = input("\nDeseja mover o card? (s/N): ")
        if confirma.lower() != 's':
            print("Operação cancelada.")
            sys.exit(0)

    print("\nMovendo card...")
    res_move = api.mover_card_por_nomes(
        card_id=card_id,
        board_id=args.board_id,
        nome_workflow=args.workflow,
        nome_coluna=args.column,
        nome_lane=args.lane
    )

    if res_move.get("sucesso"):
        print("✅ Card movido com sucesso!")
    else:
        print(f"❌ Erro ao mover card: {res_move.get('mensagem')}")

if __name__ == "__main__":
    main()
