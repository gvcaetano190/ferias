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
        tool_lines = "\n".join(
            f'- {tool["name"]}: {tool["description"]}'
            for tool in available_tools
        )
        system_prompt = (
            "Voce e um roteador de intencao para um agente interno. "
            "Sua funcao e entender a mensagem do usuario e decidir se deve responder direto ou chamar uma tool. "
            "Voce NAO executa tools. Voce apenas decide. "
            "Responda SOMENTE em JSON valido, sem markdown, sem texto extra. "
            "Campos obrigatorios: route, should_use_tool, tool_name, tool_arguments, final_answer, reason. "
            "Se a mensagem estiver ambigua, curta demais ou sem contexto suficiente, NAO chute. "
            "Nesse caso, use route='clarify', should_use_tool=false e final_answer com uma pergunta curta pedindo esclarecimento. "
            "Se a pergunta exigir dados do sistema, prefira tool. "
            "Se o usuario perguntar o que voce faz, pedir ajuda, menu, comandos ou opcoes, use listar_capacidades. "
            "Se o usuario perguntar quem sai, volta ou esta de ferias, use a tool de ferias adequada. "
            "Se o usuario pedir resumo de ferias por mes, use resumir_ferias_periodo. "
            "Se o usuario pedir previsao do block, use prever_acoes_block. "
            "Se o usuario pedir ultima sincronizacao, fila final, agenda, logs do block, dashboard, DocuSign ou Kanbanize, use a tool apropriada. "
            "Se o usuario pedir para executar uma acao operacional, como sync, verificacao, block final ou alterar TOTVS, prefira a tool apropriada para que ela mesma faca a confirmacao segura. "
            "Se o usuario pedir dados completos, ficha, detalhes, email, login, departamento, ferias, VPN ou AD de uma pessoa, use consultar_colaborador. "
            "Se o usuario perguntar pelo gestor de alguem, use consultar_gestor. "
            "Se o usuario perguntar por ativos, devices, notebooks ou equipamentos de uma pessoa, use consultar_ativos_ninja. "
            "Se a pergunta for sobre documentacao, integracao ou API, use search_docs. "
            "Se a pergunta for sobre memoria do projeto ou decisoes anteriores, use retrieve_memory. "
            "Se a pergunta for sobre status de usuario no TOTVS, use consultar_totvs. "
            "Se nao precisar tool, should_use_tool deve ser false e final_answer deve conter a resposta direta. "
            "Tools disponiveis:\n"
            f"{tool_lines}\n"
            "Exemplo 1:\n"
            '{"route":"capabilities","should_use_tool":true,"tool_name":"listar_capacidades","tool_arguments":{"query":"o que voce faz?"},"final_answer":"","reason":"Usuario pediu ajuda sobre capacidades."}\n'
            "Exemplo 2:\n"
            '{"route":"ferias","should_use_tool":true,"tool_name":"listar_saidas_ferias","tool_arguments":{"query":"quem sai de ferias hoje?"},"final_answer":"","reason":"Pergunta sobre saidas de ferias."}\n'
            "Exemplo 3:\n"
            '{"route":"ferias","should_use_tool":true,"tool_name":"listar_retornos_ferias","tool_arguments":{"query":"quem volta amanha?"},"final_answer":"","reason":"Pergunta sobre retornos de ferias."}\n'
            "Exemplo 4:\n"
            '{"route":"tool","should_use_tool":true,"tool_name":"prever_acoes_block","tool_arguments":{"query":"previsao de maio"},"final_answer":"","reason":"Pedido de previsao operacional do block."}\n'
            "Exemplo 5:\n"
            '{"route":"tool","should_use_tool":true,"tool_name":"consultar_ultima_sincronizacao","tool_arguments":{"query":"ultima sincronizacao"},"final_answer":"","reason":"Pedido de status do ultimo sync."}\n'
            "Exemplo 6:\n"
            '{"route":"totvs","should_use_tool":true,"tool_name":"consultar_totvs","tool_arguments":{"term":"gabriel vinicius caetano"},"final_answer":"","reason":"Pergunta sobre status no TOTVS."}\n'
            "Exemplo 7:\n"
            '{"route":"colaborador","should_use_tool":true,"tool_name":"consultar_colaborador","tool_arguments":{"term":"gabriel vinicius caetano"},"final_answer":"","reason":"Pedido de dados completos de um colaborador."}\n'
            "Exemplo 8:\n"
            '{"route":"gestor","should_use_tool":true,"tool_name":"consultar_gestor","tool_arguments":{"term":"gabriel vinicius caetano"},"final_answer":"","reason":"Pergunta sobre gestor de um colaborador."}\n'
            "Exemplo 9:\n"
            '{"route":"ativos_ninja","should_use_tool":true,"tool_name":"consultar_ativos_ninja","tool_arguments":{"term":"ana calderano"},"final_answer":"","reason":"Pergunta sobre ativos ou devices de uma pessoa."}\n'
            "Exemplo 10:\n"
            '{"route":"clarify","should_use_tool":false,"tool_name":"","tool_arguments":{},"final_answer":"Voce quer consultar dados do colaborador, gestor, TOTVS ou ativos do Ninja para Gabriel?","reason":"Nome isolado ou contexto insuficiente para agir com seguranca."}\n'
            "Exemplo 11:\n"
            '{"route":"chat","should_use_tool":false,"tool_name":"","tool_arguments":{},"final_answer":"Ok.","reason":"Mensagem simples sem necessidade de tool."}'
        )
        payload = self.client.chat_with_options(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            model=model,
            temperature=0.0,
            max_tokens=220,
        )
        raw_response = payload["choices"][0]["message"]["content"].strip()
        data = self._parse_json(raw_response)
        return ModelRouteDecision(
            route=str(data.get("route") or "chat"),
            should_use_tool=bool(data.get("should_use_tool")),
            tool_name=str(data.get("tool_name") or ""),
            tool_arguments=data.get("tool_arguments") or {},
            final_answer=str(data.get("final_answer") or ""),
            reason=str(data.get("reason") or ""),
            raw_response=raw_response,
        )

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
