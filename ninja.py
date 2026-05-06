from __future__ import annotations

import argparse
import os
import sys

import django


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")
django.setup()

from apps.core.ninja_service import consultar_pessoa, traduzir_tipo


def main():
    parser = argparse.ArgumentParser(description="Consulta devices e termo no NinjaOne.")
    parser.add_argument("nome", nargs="?", help="Nome da pessoa para buscar")
    args = parser.parse_args()

    nome = (args.nome or "").strip()
    if not nome:
        nome = input("Digite o nome da pessoa: ").strip()

    if not nome:
        print("Nome nao informado.")
        sys.exit(1)

    dados = consultar_pessoa(nome)
    if not dados:
        print(f"Nenhum device encontrado para: {nome}")
        return

    print("\nResultado:")
    print("-" * 40)

    for item in dados:
        print(f"Hostname: {item['displayName'] or '-'}")
        print(f"Tipo: {traduzir_tipo(item['nodeClass'])}")
        print(f"Funcionario(a): {item['matchAttrValue'] or '-'}")
        print(f"termo: {item['termo'] or 'Sem termo cadastrado'}")
        print("-" * 40)


if __name__ == "__main__":
    main()
