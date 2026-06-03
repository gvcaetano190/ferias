from __future__ import annotations

import re
from typing import Any

from django.db.utils import OperationalError, ProgrammingError
from django.utils import timezone

from apps.lang.bot_queries import BotQueryService
from apps.lang.models import LangDatabaseChangeAudit
from apps.people.models import Colaborador
from apps.lang.tools.base import BaseTool, ToolContext, _resolve_collaborator


FIELD_LABELS = {
    "gestor": "gestor",
    "departamento": "departamento",
    "login_ad": "login de AD",
    "login_totvs": "login TOTVS",
}


class AlterarColaboradorTool(BaseTool):
    name = "alterar_colaborador"
    description = "Modifica o departamento, gestor ou logins (AD/Totvs) de um colaborador existente no banco de dados."
    capability_group = "Banco de Dados"
    capability_examples = [
        "A Ana Carolina trocou de gestor, agora é o Carlos Silva",
        "O login de AD do Felipe está errado, o correto é fel.silva",
        "Muda o departamento da Sofia para Financeiro",
    ]
    requires_confirmation = True
    confirmation_message = "Você está prestes a alterar os dados de um colaborador no banco de dados. Posso prosseguir com a alteração?"

    def __init__(self, *, queries: BotQueryService | None = None) -> None:
        self.queries = queries or BotQueryService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        parsed = self._normalize_arguments(arguments)
        term = parsed["term"]
        field = parsed["field"]
        new_value = parsed["new_value"]

        if not term or not field or not new_value:
            return {"tool": self.name, "success": False, "message": "Faltam argumentos essenciais: term (nome da pessoa), field (campo a alterar) ou new_value (novo valor)."}

        allowed_fields = {"gestor", "departamento", "login_ad", "login_totvs"}
        if field not in allowed_fields:
            return {"tool": self.name, "success": False, "message": f"Campo '{field}' não permitido. Use um destes: {', '.join(allowed_fields)}"}

        try:
            colaborador, candidates, resolution_status = _resolve_collaborator(term, self.queries)
        except (OperationalError, ProgrammingError) as exc:
            return {"tool": self.name, "success": False, "message": "Banco de dados indisponível no momento.", "error_detail": str(exc)}

        if resolution_status == "multiple":
            return {
                "tool": self.name,
                "success": False,
                "message": "Encontrei mais de um colaborador parecido. Por favor, especifique melhor o nome.",
                "term": term,
                "candidates": [{"nome": item.nome, "email": item.email, "login_ad": item.login_ad} for item in candidates],
            }

        if not colaborador:
            return {"tool": self.name, "success": False, "message": f"Não encontrei colaborador para '{term}'.", "term": term}

        if field == "gestor":
            gestor_match, _, _ = _resolve_collaborator(new_value, self.queries)
            if gestor_match:
                new_value = gestor_match.nome

        old_value = getattr(colaborador, field) or ""
        
        if str(old_value) == str(new_value):
            return {
                "tool": self.name, 
                "success": True, 
                "message": f"O campo {field} de {colaborador.nome} já é '{new_value}'. Nenhuma alteração foi feita."
            }

        pending_arguments = {
            "term": colaborador.nome,
            "field": field,
            "new_value": new_value,
        }
        if not arguments.get("confirmed"):
            return {
                "tool": self.name,
                "success": False,
                "needs_confirmation": True,
                "confirmation_kind": "action",
                "message": (
                    f"Confirma alterar {FIELD_LABELS[field]} de {colaborador.nome} "
                    f"de '{old_value or '-'}' para '{new_value}'?"
                ),
                "action_summary": {
                    "action": "update_collaborator",
                    "colaborador": colaborador.nome,
                    "field": field,
                    "old_value": old_value,
                    "new_value": new_value,
                },
                "pending_arguments": pending_arguments,
            }

        setattr(colaborador, field, new_value)
        update_fields = [field]
        if hasattr(colaborador, "updated_at"):
            colaborador.updated_at = timezone.now()
            update_fields.append("updated_at")
        colaborador.save(update_fields=update_fields)

        LangDatabaseChangeAudit.objects.create(
            user_key=context.user_key,
            session_key=context.session_key,
            tool_name=self.name,
            action=LangDatabaseChangeAudit.ACTION_UPDATE,
            collaborator_id=colaborador.id,
            collaborator_name=colaborador.nome,
            field_name=field,
            old_value=str(old_value or ""),
            new_value=str(new_value or ""),
            arguments_json=pending_arguments,
        )

        return {
            "tool": self.name,
            "success": True,
            "message": (
                f"Dados atualizados com sucesso.\n"
                f"{colaborador.nome}: {FIELD_LABELS[field]} mudou de '{old_value or '-'}' para '{new_value}'."
            ),
            "colaborador": colaborador.nome,
            "campo": field,
            "valor_antigo": old_value,
            "valor_novo": new_value
        }

    def _normalize_arguments(self, arguments: dict[str, Any]) -> dict[str, str]:
        raw = str(arguments.get("query") or arguments.get("original_text") or "").strip()
        term = str(arguments.get("term") or arguments.get("nome") or "").strip()
        field = str(arguments.get("field") or arguments.get("campo") or "").strip().lower()
        new_value = str(arguments.get("new_value") or arguments.get("valor_novo") or arguments.get("value") or "").strip()

        normalized_field = {
            "ad": "login_ad",
            "login ad": "login_ad",
            "login_ad": "login_ad",
            "totvs": "login_totvs",
            "login totvs": "login_totvs",
            "login_totvs": "login_totvs",
            "area": "departamento",
            "área": "departamento",
            "setor": "departamento",
        }.get(field, field)

        if term and normalized_field and new_value:
            return {"term": term, "field": normalized_field, "new_value": new_value}

        patterns = [
            (r"(?:a|o)?\s*(?P<term>.+?)\s+trocou de gestor.*?(?:agora\s+(?:e|é)|para|pro|pra)\s+(?P<value>.+)$", "gestor"),
            (r"(?:muda|mudar|altera|alterar)\s+o?\s*gestor\s+d[aoe]\s+(?P<term>.+?)\s+(?:para|pro|pra)\s+(?P<value>.+)$", "gestor"),
            (r"(?:muda|mudar|altera|alterar)\s+o?\s*departamento\s+d[aoe]\s+(?P<term>.+?)\s+(?:para|pro|pra)\s+(?P<value>.+)$", "departamento"),
            (r"(?:muda|mudar|altera|alterar)\s+a?\s*(?:area|área|setor)\s+d[aoe]\s+(?P<term>.+?)\s+(?:para|pro|pra)\s+(?P<value>.+)$", "departamento"),
            (r"login\s+d[eo]\s+ad\s+d[aoe]\s+(?P<term>.+?)\s+.*?correto\s+(?:e|é)\s+(?P<value>\S+)", "login_ad"),
            (r"login\s+ad\s+d[aoe]\s+(?P<term>.+?)\s+(?:para|pro|pra)\s+(?P<value>\S+)", "login_ad"),
            (r"login\s+totvs\s+d[aoe]\s+(?P<term>.+?)\s+(?:para|pro|pra)\s+(?P<value>\S+)", "login_totvs"),
        ]
        for pattern, candidate_field in patterns:
            match = re.search(pattern, raw, flags=re.IGNORECASE)
            if match:
                return {
                    "term": self._clean_value(match.group("term")),
                    "field": candidate_field,
                    "new_value": self._clean_value(match.group("value")),
                }
        return {"term": term, "field": normalized_field, "new_value": new_value}

    def _clean_value(self, value: str) -> str:
        return " ".join((value or "").strip(" .,:;").split())


class CriarColaboradorTool(BaseTool):
    name = "criar_colaborador"
    description = "Cria um novo colaborador no banco de dados. Use isso APENAS quando for explícito que a pessoa é NOVA (entrou na empresa, foi contratada)."
    capability_group = "Banco de Dados"
    capability_examples = [
        "Entrou uma pessoa nova hoje, o nome é João da Silva Prado, no setor de Engenharia.",
        "Cadastra o Ricardo Mello. O gestor dele vai ser o Marcos."
    ]
    requires_confirmation = True
    confirmation_message = "Você está prestes a criar um NOVO colaborador no banco de dados. Posso prosseguir?"

    def __init__(self, *, queries: BotQueryService | None = None) -> None:
        self.queries = queries or BotQueryService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        parsed = self._normalize_arguments(arguments)
        nome = parsed["nome"]
        if not nome:
            return {"tool": self.name, "success": False, "message": "O nome do colaborador é obrigatório para o cadastro."}

        departamento = parsed["departamento"]
        gestor = parsed["gestor"]
        email = parsed["email"]

        colab = Colaborador.objects.filter(nome__iexact=nome).first()
        if colab:
            return {
                "tool": self.name, 
                "success": False, 
                "message": f"Já existe um colaborador com o nome '{nome}' no banco de dados. Se precisar alterar algo, use a ferramenta alterar_colaborador."
            }

        if gestor:
            gestor_match, _, _ = _resolve_collaborator(gestor, self.queries)
            if gestor_match:
                gestor = gestor_match.nome

        pending_arguments = {
            "nome": nome,
            "departamento": departamento,
            "gestor": gestor,
            "email": email,
        }
        if not arguments.get("confirmed"):
            details = [f"nome '{nome}'"]
            if departamento:
                details.append(f"departamento '{departamento}'")
            if gestor:
                details.append(f"gestor '{gestor}'")
            if email:
                details.append(f"email '{email}'")
            return {
                "tool": self.name,
                "success": False,
                "needs_confirmation": True,
                "confirmation_kind": "action",
                "message": f"Confirma criar novo colaborador com {', '.join(details)}?",
                "action_summary": {
                    "action": "create_collaborator",
                    **pending_arguments,
                },
                "pending_arguments": pending_arguments,
            }

        new_colab = Colaborador.objects.create(
            nome=nome,
            departamento=departamento,
            gestor=gestor,
            email=email,
            created_at=timezone.now(),
            updated_at=timezone.now(),
        )

        LangDatabaseChangeAudit.objects.create(
            user_key=context.user_key,
            session_key=context.session_key,
            tool_name=self.name,
            action=LangDatabaseChangeAudit.ACTION_CREATE,
            collaborator_id=new_colab.id,
            collaborator_name=new_colab.nome,
            new_value=new_colab.nome,
            arguments_json=pending_arguments,
        )

        return {
            "tool": self.name,
            "success": True,
            "message": f"Colaborador {new_colab.nome} criado com sucesso no banco de dados.",
            "colaborador": {
                "id": new_colab.id,
                "nome": new_colab.nome,
                "departamento": new_colab.departamento,
                "gestor": new_colab.gestor,
                "email": new_colab.email
            }
        }

    def _normalize_arguments(self, arguments: dict[str, Any]) -> dict[str, str]:
        raw = str(arguments.get("query") or arguments.get("original_text") or "").strip()
        nome = str(arguments.get("nome") or arguments.get("name") or "").strip()
        departamento = str(arguments.get("departamento") or arguments.get("setor") or arguments.get("area") or "").strip()
        gestor = str(arguments.get("gestor") or "").strip()
        email = str(arguments.get("email") or "").strip()

        if not nome:
            name_patterns = [
                r"nome\s+(?:e|é)\s+(?P<name>[^,.]+)",
                r"(?:cadastra|cadastrar|cria|criar)\s+(?:o|a)?\s*(?P<name>[^,.]+)",
                r"pessoa nova.*?(?:chama|nome\s+(?:e|é))\s+(?P<name>[^,.]+)",
            ]
            for pattern in name_patterns:
                match = re.search(pattern, raw, flags=re.IGNORECASE)
                if match:
                    nome = self._clean_value(match.group("name"))
                    break
        if not departamento:
            match = re.search(r"(?:setor|departamento|area|área)\s+d[eoa]\s+(?P<value>[^,.]+)", raw, flags=re.IGNORECASE)
            if match:
                departamento = self._clean_value(match.group("value"))
        if not gestor:
            match = re.search(r"gestor(?:\s+dele|\s+dela)?\s+(?:vai ser|sera|será|e|é)\s+(?P<value>[^,.]+)", raw, flags=re.IGNORECASE)
            if match:
                gestor = self._clean_value(match.group("value"))
        if not email:
            match = re.search(r"[\w.\-+]+@[\w.\-]+\.\w+", raw)
            if match:
                email = match.group(0)

        return {
            "nome": nome,
            "departamento": departamento,
            "gestor": gestor,
            "email": email,
        }

    def _clean_value(self, value: str) -> str:
        return " ".join((value or "").strip(" .,:;").split())
