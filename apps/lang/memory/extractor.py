from __future__ import annotations

import json
import re
from typing import Any

from apps.lang.memory.service import normalize_text
from apps.lang.memory_types import MemoryCandidate
from integrations.lmstudio.client import LMStudioClient, LMStudioClientError


JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)


class MemoryExtractor:
    """Extrai candidatos de memoria usando IA, com fallback heuristico."""

    OPERATIONAL_ROUTES = {"colaborador", "gestor", "totvs", "ativos_ninja"}

    def __init__(self, *, client: LMStudioClient | None = None) -> None:
        self.client = client or LMStudioClient()

    def extract(
        self,
        *,
        user_input: str,
        final_answer: str,
        route: str,
        tool_calls: list[dict] | None = None,
        model: str | None = None,
    ) -> MemoryCandidate:
        candidate = self._extract_with_model(
            user_input=user_input,
            final_answer=final_answer,
            route=route,
            tool_calls=tool_calls or [],
            model=model,
        )
        if candidate is not None:
            return candidate
        return self._extract_with_heuristic(user_input=user_input, route=route)

    def _extract_with_model(
        self,
        *,
        user_input: str,
        final_answer: str,
        route: str,
        tool_calls: list[dict],
        model: str | None,
    ) -> MemoryCandidate | None:
        if route in self.OPERATIONAL_ROUTES:
            return MemoryCandidate(False, reason="Rotas operacionais com dados pessoais nao viram memoria automatica.")

        system_prompt = (
            "Voce e um subagente extrator de memoria de um sistema interno. "
            "Decida se a conversa contem memoria duravel para futuras interacoes. "
            "Guarde apenas preferencias do usuario, decisoes tecnicas, contexto do projeto, regras operacionais "
            "ou restricoes tecnicas. Nao guarde dados pessoais de colaboradores, emails, logins, status, ativos, "
            "tokens, senhas ou resultados pontuais de consultas. "
            "Classifique memory_type como: semantic, episodic, procedural ou preference. "
            "semantic=fato duravel; episodic=decisao/evento ocorrido; procedural=como agir/fazer; preference=preferencia do usuario. "
            "Responda SOMENTE JSON valido com: should_store, memory_type, category, content, importance, confidence, reason. "
            "Categorias permitidas: user_preference, project_context, technical_constraint, decision, "
            "integration_context, operational_rule, business_fact. "
            "Se nao for memoria duravel, should_store=false e content vazio."
        )
        user_payload = {
            "route": route,
            "user_input": user_input,
            "final_answer": final_answer[:1200],
            "tool_names": [item.get("tool") for item in tool_calls if isinstance(item, dict)],
        }
        try:
            payload = self.client.chat_with_options(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                ],
                model=model,
                temperature=0.0,
                max_tokens=180,
                response_format=self._memory_schema(),
                enable_thinking=False,
                reasoning_effort="none",
            )
            message = payload["choices"][0]["message"]
            raw = str(message.get("content") or message.get("reasoning_content") or "").strip()
            data = self._parse_json(raw)
        except (LMStudioClientError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
            return None

        return MemoryCandidate(
            should_store=bool(data.get("should_store")),
            content=str(data.get("content") or ""),
            memory_type=str(data.get("memory_type") or "semantic"),
            category=str(data.get("category") or "project_context"),
            importance=max(0, min(int(data.get("importance") or 3), 9)),
            confidence=max(0.0, min(float(data.get("confidence") or 0.7), 1.0)),
            reason=str(data.get("reason") or ""),
        )

    def _extract_with_heuristic(self, *, user_input: str, route: str) -> MemoryCandidate:
        normalized = normalize_text(user_input)
        if route in self.OPERATIONAL_ROUTES:
            return MemoryCandidate(False, reason="Rota operacional nao elegivel para memoria automatica.")
        triggers = (
            "lembre",
            "memorize",
            "decidimos",
            "decisão",
            "decisao",
            "sempre",
            "nunca",
            "prefiro",
            "preferencia",
            "preferência",
            "regra",
        )
        if not any(trigger in normalized for trigger in triggers):
            return MemoryCandidate(False, reason="Sem gatilho claro de memoria.")
        memory_type, category = self._classify_heuristic(normalized)
        return MemoryCandidate(
            should_store=True,
            content=user_input,
            memory_type=memory_type,
            category=category,
            importance=5,
            confidence=0.55,
            reason="Heuristica detectou pedido/decisao memoravel.",
        )

    def _memory_schema(self) -> dict[str, Any]:
        return {
            "type": "json_schema",
            "json_schema": {
                "name": "memory_candidate",
                "schema": {
                    "type": "object",
                    "properties": {
                        "should_store": {"type": "boolean"},
                        "memory_type": {"type": "string"},
                        "category": {"type": "string"},
                        "content": {"type": "string"},
                        "importance": {"type": "integer"},
                        "confidence": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["should_store", "content"],
                },
            },
        }

    def _classify_heuristic(self, normalized: str) -> tuple[str, str]:
        if any(term in normalized for term in ("prefiro", "preferencia", "preferência")):
            return "preference", "user_preference"
        if any(term in normalized for term in ("sempre", "nunca", "como fazer", "fluxo", "processo")):
            return "procedural", "operational_rule"
        if any(term in normalized for term in ("decidimos", "decisão", "decisao")):
            return "episodic", "decision"
        return "semantic", "project_context"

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


__all__ = ["MemoryExtractor"]
