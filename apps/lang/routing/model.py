from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from integrations.lmstudio.client import LMStudioClient


JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)


@dataclass
class ModelRouteDecision:
    route: str
    should_use_tool: bool
    tool_name: str
    tool_arguments: dict[str, Any]
    final_answer: str
    reason: str
    raw_response: str
    usage: dict[str, int]
    elapsed_seconds: float


class ModelRouter:
    def __init__(self, client: LMStudioClient | None = None) -> None:
        self.client = client or LMStudioClient()

    def decide(
        self,
        *,
        text: str,
        available_tools: list[dict[str, str]],
        model: str | None = None,
    ) -> ModelRouteDecision:
        system_prompt = (
            "Voce roteia mensagens para tools. Retorne apenas o JSON do schema. "
            "Se uma tool resolver o pedido, preencha tool_name e tool_arguments. "
            "Se o usuario so pedir ajuda/formato/exemplo, deixe tool_name vazio e responda em final_answer de forma natural. "
            "IMPORTANTE: NUNCA mencione palavras tecnicas como 'tool', 'tool_name', 'tool_arguments' ou nomes de variaveis na final_answer. "
            "Para termo/comodato, responda exatamente com este texto (incluindo as quebras de linha com \\n): 'Para criar um termo de comodato, preciso que você me forneça o nome completo da pessoa, o modelo do equipamento, hostname, numero de serie e informar se a pessoa já possui monitor, mouse e teclado. Com esses dados, posso gerar o documento para você.\\n\\nExemplos de como você pode me pedir:\\n- Quero criar o termo para o Gabriel Vinicius Caetano, Notebook Dell G15, ST: ST225009, Hostname: PRINTI145\\n- Quero criar o termo para o Gabriel Vinicius Caetano, Notebook Dell G15, ST: ST225009, Hostname: PRINTI145 mais um monitor dell se2216 ST:1124fdds mais um kit mouse e teclado' "
            "Ao extrair dados para tool, ativo_texto deve manter os equipamentos em uma linha. "
            "Tools disponiveis: "
            f"{self._compact_tool_list(available_tools)}. "
            "Nao invente dados."
        )
        payload = self.client.chat_with_options(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"{text}\n/no_think"},
            ],
            model=model,
            temperature=0.0,
            max_tokens=400,
            response_format=self._route_schema(),
            enable_thinking=False,
            reasoning_effort="none",
        )
        message = payload["choices"][0]["message"]
        raw_response = json.dumps(message, ensure_ascii=False)
        tool_call_decision = self._decision_from_tool_call(message, payload)
        if tool_call_decision is not None:
            return tool_call_decision

        raw_text = str(message.get("content") or message.get("reasoning_content") or "").strip()
        if not raw_text:
            raise ValueError("LM Studio nao retornou JSON nem tool_call.")
        if not raw_text.lstrip().startswith("{"):
            return ModelRouteDecision(
                route="chat",
                should_use_tool=False,
                tool_name="",
                tool_arguments={},
                final_answer=raw_text,
                reason="Modelo respondeu diretamente sem chamar tool.",
                raw_response=raw_response,
                usage=payload.get("usage") or {},
                elapsed_seconds=payload.get("_request_elapsed_seconds") or 0.0,
            )

        data = self._parse_json(raw_text)
        tool_name = str(data.get("tool_name") or "")
        tool_arguments = data.get("tool_arguments") or {}
        if tool_name == "gerar_termo_comodato" and not tool_arguments:
            tool_arguments = {
                key: data[key]
                for key in ("nome_colaborador", "ativo_texto", "query")
                if data.get(key)
            }
        return ModelRouteDecision(
            route=str(data.get("route") or self._route_for_tool(tool_name) if tool_name else "chat"),
            should_use_tool=bool(tool_name or data.get("should_use_tool")),
            tool_name=tool_name,
            tool_arguments=tool_arguments,
            final_answer=str(data.get("final_answer") or ""),
            reason=str(data.get("reason") or ""),
            raw_response=raw_response,
            usage=payload.get("usage") or {},
            elapsed_seconds=payload.get("_request_elapsed_seconds") or 0.0,
        )

    def _decision_from_tool_call(self, message: dict[str, Any], payload: dict[str, Any]) -> ModelRouteDecision | None:
        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            return None

        first_call = tool_calls[0]
        function = first_call.get("function") or {}
        name = str(function.get("name") or "")
        raw_arguments = function.get("arguments") or {}
        if isinstance(raw_arguments, str):
            arguments = json.loads(raw_arguments or "{}")
        elif isinstance(raw_arguments, dict):
            arguments = raw_arguments
        else:
            arguments = {}

        return ModelRouteDecision(
            route=self._route_for_tool(name),
            should_use_tool=bool(name),
            tool_name=name,
            tool_arguments=arguments,
            final_answer="",
            reason="Modelo chamou tool nativamente.",
            raw_response=json.dumps(message, ensure_ascii=False),
            usage=payload.get("usage") or {},
            elapsed_seconds=payload.get("_request_elapsed_seconds") or 0.0,
        )

    def _compact_tool_list(self, available_tools: list[dict[str, Any]]) -> str:
        return ", ".join(str(tool.get("name") or "") for tool in available_tools if tool.get("name"))

    def _route_schema(self) -> dict[str, Any]:
        return {
            "type": "json_schema",
            "json_schema": {
                "name": "lang_route",
                "schema": {
                    "type": "object",
                    "properties": {
                        "route": {"type": "string"},
                        "tool_name": {"type": "string"},
                        "tool_arguments": {
                            "type": "object",
                            "properties": {
                                "query": {"type": "string"},
                                "term": {"type": "string"},
                                "nome_colaborador": {"type": "string"},
                                "ativo_texto": {"type": "string"},
                                "direction": {"type": "string"},
                                "field": {"type": "string"},
                                "new_value": {"type": "string"},
                            },
                        },
                        "final_answer": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["tool_name"],
                },
            },
        }

    def _route_for_tool(self, name: str) -> str:
        if name in {
            "listar_saidas_ferias",
            "listar_retornos_ferias",
            "listar_ausentes_ferias",
            "consultar_ferias_colaborador",
            "resumir_ferias_periodo",
        }:
            return "ferias"
        if name == "listar_capacidades":
            return "capabilities"
        if name == "consultar_colaborador":
            return "colaborador"
        if name == "consultar_gestor":
            return "gestor"
        if name == "consultar_totvs":
            return "totvs"
        if name == "consultar_ativos_ninja":
            return "ativos_ninja"
        if name == "search_docs":
            return "docs"
        if name == "retrieve_memory":
            return "memory"
        return "tool"

    def _parse_json(self, raw_response: str) -> dict[str, Any]:
        candidate = raw_response.strip()
        fenced = JSON_BLOCK_RE.search(candidate)
        if fenced:
            candidate = fenced.group(1).strip()
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = candidate[start : end + 1]
        return json.loads(candidate)


__all__ = ["ModelRouteDecision", "ModelRouter"]
