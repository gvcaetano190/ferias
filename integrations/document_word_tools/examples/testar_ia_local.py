from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path
from typing import Any

from document_word_tools import executar_tool_documento


DEFAULT_URL = "http://127.0.0.1:1234/v1/chat/completions"
DEFAULT_MODEL = "qwen/qwen3.5-9b"
SYSTEM_PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "document_agent_system.txt"


def main() -> None:
    parser = argparse.ArgumentParser(description="Usa a IA local do LM Studio para criar e validar documentos.")
    parser.add_argument(
        "mensagem",
        nargs="?",
        default="Crie o termo do Gabriel Vinicius Caetano para Notebook Dell G15 PRINTI123 ST1213GG com Kit Mouse e Teclado.",
    )
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--max-steps", type=int, default=3)
    args = parser.parse_args()

    system = SYSTEM_PROMPT.read_text(encoding="utf-8")
    messages: list[dict[str, str]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": f"{args.mensagem} /no_think"},
    ]
    arquivo_criado = ""
    validacao: dict[str, Any] | None = None
    tools_chamadas: list[str] = []
    total_elapsed = 0.0
    total_completion_tokens = 0
    total_tokens = 0

    for step in range(1, args.max_steps + 1):
        ia_result = chamar_ia(args.url, args.model, messages)
        answer = ia_result["content"]
        total_elapsed += ia_result["elapsed_seconds"]
        total_completion_tokens += ia_result["completion_tokens"]
        total_tokens += ia_result["total_tokens"]
        print(f"\nIA step {step}:")
        print(answer)
        print_metricas_ia(ia_result)

        try:
            tool_call = json.loads(answer)
        except json.JSONDecodeError:
            break

        tool = tool_call.get("tool")
        tool_args = tool_call.get("args", {})
        if not tool:
            break
        tools_chamadas.append(str(tool))

        result = executar_tool_documento(str(tool), tool_args)
        print(f"\nResultado {tool}:")
        print(json.dumps(result, ensure_ascii=False, indent=2))

        if tool in {"criar_documento", "criar_termo_comodato", "gerar_termo_comodato"}:
            arquivo_criado = str(result.get("arquivo_saida") or "")
        if tool == "gerar_termo_comodato":
            validacao = result.get("validacao") if isinstance(result.get("validacao"), dict) else result
            break

        if tool == "validar_termo_comodato":
            validacao = result
            break

        messages.extend(
            [
                {"role": "assistant", "content": answer},
                {
                    "role": "user",
                    "content": f"Resultado da tool {tool}: {json.dumps(result, ensure_ascii=False)}\nContinue o fluxo. /no_think",
                },
            ]
        )

    if arquivo_criado:
        print("\nDocumento criado:")
        print(arquivo_criado)
    if validacao is not None:
        print("\nValidação:")
        print("ok" if validacao.get("valido") is True else "falhou")
    if tools_chamadas:
        print("\nTools chamadas:")
        print(" -> ".join(tools_chamadas))
    if total_elapsed:
        print("\nMétricas totais da IA:")
        print(f"tempo IA: {total_elapsed:.2f}s")
        if total_completion_tokens:
            print(f"tokens de resposta: {total_completion_tokens}")
            print(f"tokens/s resposta: {total_completion_tokens / total_elapsed:.2f}")
        if total_tokens:
            print(f"tokens totais: {total_tokens}")
            print(f"tokens/s total: {total_tokens / total_elapsed:.2f}")


def chamar_ia(url: str, model: str, messages: list[dict[str, str]]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 500,
        "enable_thinking": False,
        "chat_template_kwargs": {"enable_thinking": False},
        "reasoning": {"effort": "none"},
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    started_at = time.perf_counter()
    with urllib.request.urlopen(request, timeout=120) as response:
        data = json.loads(response.read().decode("utf-8"))
    elapsed = time.perf_counter() - started_at
    usage = data.get("usage") or {}
    completion_tokens = int(usage.get("completion_tokens") or 0)
    total_tokens_value = int(usage.get("total_tokens") or 0)
    return {
        "content": str(data["choices"][0]["message"]["content"]).strip(),
        "elapsed_seconds": elapsed,
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens_value,
        "completion_tokens_per_second": completion_tokens / elapsed if completion_tokens else 0.0,
        "total_tokens_per_second": total_tokens_value / elapsed if total_tokens_value else 0.0,
    }


def print_metricas_ia(result: dict[str, Any]) -> None:
    print("\nMétricas IA:")
    print(f"tempo: {result['elapsed_seconds']:.2f}s")
    if result["completion_tokens"]:
        print(f"tokens resposta: {result['completion_tokens']}")
        print(f"tokens/s resposta: {result['completion_tokens_per_second']:.2f}")
    if result["total_tokens"]:
        print(f"tokens totais: {result['total_tokens']}")
        print(f"tokens/s total: {result['total_tokens_per_second']:.2f}")


if __name__ == "__main__":
    main()
