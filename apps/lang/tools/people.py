from __future__ import annotations

import re
from typing import Any

from apps.lang.bot_queries import BotQueryService
from apps.core.ninja_service import consultar_pessoa, traduzir_tipo
from apps.people.models import Colaborador
from apps.totvs.services import TotvsIntegrationService
from apps.lang.tools.base import BaseTool, ToolContext, _resolve_collaborator
from django.db.utils import OperationalError, ProgrammingError
from integrations.totvs.client import TotvsClientError


class ConsultarTotvsTool(BaseTool):
    name = "consultar_totvs"
    description = "Consulta o status real de um colaborador no TOTVS a partir de nome, email ou login."
    capability_group = "Colaboradores"
    capability_examples = ["status TOTVS da Maria", "o Gabriel tem usuario no TOTVS?"]

    def __init__(self, *, queries: BotQueryService | None = None, totvs_service: TotvsIntegrationService | None = None) -> None:
        self.queries = queries or BotQueryService()
        self.totvs_service = totvs_service or TotvsIntegrationService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        raw_text = str(arguments.get("original_text") or arguments.get("term") or arguments.get("query") or "").strip()
        term = self._extract_term(str(arguments.get("term") or arguments.get("query") or raw_text).strip())
        if not term:
            return {"tool": self.name, "success": False, "message": "Nenhum termo informado para consulta TOTVS."}
        try:
            if self._should_search_multiple(raw_text):
                return self._run_multiple(term)
            colaborador, candidates, resolution_status = _resolve_collaborator(term, self.queries)
        except (OperationalError, ProgrammingError) as exc:
            return {
                "tool": self.name,
                "success": False,
                "message": "A base local de colaboradores nao esta disponivel neste ambiente. Verifique o banco e as migrations.",
                "term": term,
                "error_detail": str(exc),
            }
        if resolution_status == "multiple":
            return {
                "tool": self.name,
                "success": False,
                "needs_confirmation": True,
                "message": "Encontrei mais de um colaborador parecido com esse nome. Confirme qual deles voce quer consultar:",
                "term": term,
                "candidates": [{"nome": item.nome, "email": item.email, "login_ad": item.login_ad} for item in candidates],
            }
        if not colaborador:
            return {"tool": self.name, "success": False, "message": f"Nao encontrei colaborador para '{term}'.", "term": term}
        identifier = colaborador.login_ad or colaborador.email or term
        try:
            resolved = self.totvs_service.consultar_usuario(identifier)
        except TotvsClientError as exc:
            return {
                "tool": self.name,
                "success": False,
                "message": str(exc),
                "term": term,
                "colaborador": {"nome": colaborador.nome, "email": colaborador.email, "login_ad": colaborador.login_ad},
            }
        return {
            "tool": self.name,
            "success": True,
            "term": term,
            "colaborador": {"nome": colaborador.nome, "email": colaborador.email, "login_ad": colaborador.login_ad},
            "totvs": {
                "identifier": resolved.identifier,
                "user_id": resolved.user_id,
                "username": resolved.username,
                "active": resolved.active,
                "status": resolved.status,
                "found": resolved.found,
            },
        }

    def _run_multiple(self, term: str) -> dict[str, Any]:
        collaborators = list(Colaborador.objects.filter(nome__icontains=term).order_by("nome")[:10])
        if not collaborators:
            return {"tool": self.name, "success": False, "message": f"Nao encontrei colaboradores com '{term}'.", "term": term}
        items: list[dict[str, Any]] = []
        for colaborador in collaborators:
            identifier = colaborador.login_ad or colaborador.email or colaborador.nome
            try:
                resolved = self.totvs_service.consultar_usuario(identifier)
                items.append({
                    "nome": colaborador.nome,
                    "email": colaborador.email,
                    "login_ad": colaborador.login_ad,
                    "totvs_username": resolved.username,
                    "totvs_status": resolved.status,
                    "found": resolved.found,
                    "active": resolved.active,
                })
            except TotvsClientError as exc:
                if exc.status_code == 404:
                    items.append({
                        "nome": colaborador.nome,
                        "email": colaborador.email,
                        "login_ad": colaborador.login_ad,
                        "totvs_username": "",
                        "totvs_status": "NP",
                        "found": False,
                        "active": False,
                    })
                else:
                    items.append({
                        "nome": colaborador.nome,
                        "email": colaborador.email,
                        "login_ad": colaborador.login_ad,
                        "totvs_username": "",
                        "totvs_status": "ERRO",
                        "found": False,
                        "active": False,
                        "message": str(exc),
                    })
        return {"tool": self.name, "success": True, "term": term, "multiple": True, "items": items, "count": len(items)}

    def _extract_term(self, raw: str) -> str:
        value = (raw or "").strip()
        if not value:
            return ""
        specialized_patterns = [
            r"^tem algum\s+(.+?)\s+que tenha usuario no totvs\??$",
            r"^tem algum\s+(.+?)\s+que tenha usuário no totvs\??$",
            r"^tem alguem\s+(.+?)\s+no totvs\??$",
            r"^quais\s+(.+?)\s+tem\s+totvs\??$",
        ]
        for pattern in specialized_patterns:
            match = re.match(pattern, value, flags=re.IGNORECASE)
            if match:
                return " ".join(match.group(1).split())
        patterns = [
            r"^totvs\s+",
            r"^o\s+",
            r"\s+tem\s+usuario\s+no\s+totvs\??$",
            r"\s+tem\s+usuário\s+no\s+totvs\??$",
            r"\s+tem\s+totvs\??$",
            r"\s+possui\s+totvs\??$",
            r"\s+no\s+totvs\??$",
            r"\s+esta\s+no\s+totvs\??$",
            r"\s+está\s+no\s+totvs\??$",
            r"\s+status\s+totvs\??$",
            r"\?$",
        ]
        normalized = value
        for pattern in patterns:
            normalized = re.sub(pattern, " ", normalized, flags=re.IGNORECASE).strip()
        return " ".join(normalized.split())

    def _should_search_multiple(self, raw: str) -> bool:
        normalized = " ".join((raw or "").strip().lower().split())
        indicators = ("tem algum", "tem alguem", "tem alguém", "quais", "lista", "mostra", "procura", "buscar")
        return any(item in normalized for item in indicators)


class ConsultarColaboradorTool(BaseTool):
    name = "consultar_colaborador"
    description = "Consulta dados 360 de um colaborador por nome, email ou login."
    capability_group = "Colaboradores"
    capability_examples = ["buscar dados da Ana", "me mostra a ficha do Gabriel"]

    def __init__(self, *, queries: BotQueryService | None = None) -> None:
        self.queries = queries or BotQueryService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        term = self._extract_term(str(arguments.get("term") or arguments.get("query") or "").strip())
        if not term:
            return {"tool": self.name, "success": False, "message": "Nenhum termo informado para consulta de colaborador."}
        try:
            colaborador, candidates, resolution_status = _resolve_collaborator(term, self.queries)
        except (OperationalError, ProgrammingError) as exc:
            return {"tool": self.name, "success": False, "message": "A base local de colaboradores nao esta disponivel neste ambiente.", "error_detail": str(exc)}
        if resolution_status == "multiple":
            return {
                "tool": self.name,
                "success": False,
                "needs_confirmation": True,
                "message": "Encontrei mais de um colaborador parecido com esse nome. Confirme qual deles voce quer consultar:",
                "term": term,
                "candidates": [{"nome": item.nome, "email": item.email, "login_ad": item.login_ad} for item in candidates],
            }
        dados = self.queries.buscar_colaborador(colaborador.nome if colaborador else term)
        if not dados:
            return {"tool": self.name, "success": False, "message": f"Nao encontrei colaborador para '{term}'.", "term": term}
        return {"tool": self.name, "success": True, "term": term, "colaborador": dados}

    def _extract_term(self, raw: str) -> str:
        value = (raw or "").strip()
        patterns = [
            r"^buscar\s+", r"^colaborador\s+", r"^dados do\s+", r"^dados da\s+",
            r"^qual departamento o\s+", r"^qual departamento a\s+", r"^de qual departamento o\s+",
            r"^de qual departamento a\s+", r"^qual o departamento do\s+", r"^qual o departamento da\s+",
            r"^departamento do\s+", r"^departamento da\s+", r"\?$", r"\s+é$", r"\s+e$"
        ]
        for pattern in patterns:
            value = re.sub(pattern, " ", value, flags=re.IGNORECASE).strip()
        return " ".join(value.split())


class ConsultarGestorTool(BaseTool):
    name = "consultar_gestor"
    description = "Consulta o gestor de um colaborador por nome ou email."
    capability_group = "Colaboradores"
    capability_examples = ["quem e o gestor da Ana?", "gestor joao"]

    def __init__(self, *, queries: BotQueryService | None = None) -> None:
        self.queries = queries or BotQueryService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        term = self._extract_term(str(arguments.get("term") or arguments.get("query") or "").strip())
        if not term:
            return {"tool": self.name, "success": False, "message": "Nenhum termo informado para consulta de gestor."}
        try:
            colaborador, candidates, resolution_status = _resolve_collaborator(term, self.queries)
        except (OperationalError, ProgrammingError) as exc:
            return {"tool": self.name, "success": False, "message": "A base local de colaboradores nao esta disponivel neste ambiente.", "error_detail": str(exc)}
        if resolution_status == "multiple":
            return {
                "tool": self.name,
                "success": False,
                "needs_confirmation": True,
                "message": "Encontrei mais de um colaborador parecido com esse nome. Confirme qual deles voce quer consultar:",
                "term": term,
                "candidates": [{"nome": item.nome, "email": item.email, "login_ad": item.login_ad} for item in candidates],
            }
        dados = self.queries.buscar_gestor(colaborador.nome if colaborador else term)
        if not dados:
            return {"tool": self.name, "success": False, "message": f"Nao encontrei gestor para '{term}'.", "term": term}
        return {"tool": self.name, "success": True, "term": term, "gestor": dados}

    def _extract_term(self, raw: str) -> str:
        value = (raw or "").strip()
        for pattern in (r"^gestor\s+do\s+", r"^gestor\s+da\s+", r"^gestor\s+", r"^quem e o gestor do\s+", r"^quem é o gestor do\s+", r"\?$"):
            value = re.sub(pattern, " ", value, flags=re.IGNORECASE).strip()
        return " ".join(value.split())


class ConsultarAtivosNinjaTool(BaseTool):
    name = "consultar_ativos_ninja"
    description = "Consulta os ativos/devices de uma pessoa no NinjaOne."
    capability_group = "Colaboradores"
    capability_examples = ["quais ativos o Joao tem?", "me mostra os notebooks da Ana"]

    def __init__(self, *, queries: BotQueryService | None = None) -> None:
        self.queries = queries or BotQueryService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        raw_text = str(arguments.get("original_text") or arguments.get("term") or arguments.get("query") or "").strip()
        term = self._extract_term(str(arguments.get("term") or arguments.get("query") or raw_text).strip())
        if not term:
            return {"tool": self.name, "success": False, "message": "Nenhum termo informado para consulta de ativos."}
        try:
            colaborador, candidates, resolution_status = _resolve_collaborator(term, self.queries)
        except (OperationalError, ProgrammingError) as exc:
            return {"tool": self.name, "success": False, "message": "A base local de colaboradores nao esta disponivel neste ambiente.", "error_detail": str(exc)}
        if resolution_status == "multiple":
            return {
                "tool": self.name,
                "success": False,
                "needs_confirmation": True,
                "message": "Encontrei mais de um colaborador parecido com esse nome. Confirme qual deles voce quer consultar:",
                "term": term,
                "candidates": [{"nome": item.nome, "email": item.email, "login_ad": item.login_ad} for item in candidates],
            }
        if not colaborador:
            return {"tool": self.name, "success": False, "message": f"Nao encontrei colaborador para '{term}'.", "term": term}
        try:
            devices = consultar_pessoa(colaborador.nome, identificadores=[colaborador.nome or "", colaborador.email or "", colaborador.login_ad or ""])
        except Exception as exc:
            return {
                "tool": self.name,
                "success": False,
                "message": f"Falha ao consultar ativos no Ninja: {exc}",
                "term": term,
                "colaborador": {"nome": colaborador.nome, "email": colaborador.email, "login_ad": colaborador.login_ad},
            }
        items = [{"hostname": device.get("displayName") or "-", "tipo": traduzir_tipo(device.get("nodeClass", "")), "termo": device.get("termo") or "Sem termo cadastrado"} for device in devices or []]
        return {
            "tool": self.name,
            "success": True,
            "term": term,
            "colaborador": {"nome": colaborador.nome, "email": colaborador.email, "login_ad": colaborador.login_ad},
            "items": items,
            "count": len(items),
        }

    def _extract_term(self, raw: str) -> str:
        value = (raw or "").strip()
        patterns = [
            r"^quais ativos a\s+", r"^quais ativos o\s+", r"^quais ativos\s+",
            r"^quais devices a\s+", r"^quais devices o\s+",
            r"^quais equipamentos a\s+", r"^quais equipamentos o\s+",
            r"\s+tem\??$", r"\?$",
        ]
        for pattern in patterns:
            value = re.sub(pattern, " ", value, flags=re.IGNORECASE).strip()
        return " ".join(value.split())
