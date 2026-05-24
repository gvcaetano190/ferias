from __future__ import annotations

import argparse
import json

from document_word_tools import executar_tool_documento, listar_tools_documento


def main() -> None:
    parser = argparse.ArgumentParser(description="Executa uma tool de documento por JSON.")
    parser.add_argument("tool", nargs="?", help="Nome da tool")
    parser.add_argument("args_json", nargs="?", help="JSON com argumentos da tool")
    parser.add_argument("--list", action="store_true", help="Lista tools disponiveis")
    args = parser.parse_args()

    if args.list:
        print(json.dumps(listar_tools_documento(), ensure_ascii=False, indent=2))
        return

    if not args.tool or not args.args_json:
        parser.error("Informe tool e args_json, ou use --list.")

    payload = json.loads(args.args_json)
    result = executar_tool_documento(args.tool, payload)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
