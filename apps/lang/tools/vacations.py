from __future__ import annotations

from datetime import date, timedelta
from calendar import monthrange
import re
from typing import Any

from apps.lang.tools.base import (
    BaseTool,
    ToolContext,
    MESES,
    _normalize_person_text,
    _parse_month_year,
    _parse_reference_date,
    _resolve_collaborator,
    _serialize_vacation_item,
)
from apps.lang.bot_queries import BotQueryService
from apps.people.models import Ferias


def _extract_vacation_filters(arguments: dict[str, Any]) -> dict[str, str]:
    raw = str(arguments.get("query") or arguments.get("original_text") or "")
    return {
        "raw": raw,
        "normalized": _normalize_person_text(raw),
        "department": str(arguments.get("department") or "").strip(),
        "manager": str(arguments.get("manager") or "").strip(),
    }


def _infer_text_filter(normalized: str, markers: tuple[str, ...]) -> str:
    for marker in markers:
        if marker in normalized:
            value = normalized.split(marker, 1)[1].strip()
            for stop_marker in (
                " do gestor ",
                " da gestora ",
                " do manager ",
                " da lider ",
                " da lideranca ",
                " entre ",
                " de ",
            ):
                if stop_marker in value:
                    value = value.split(stop_marker, 1)[0].strip()
            return value
    return ""


def _strip_known_segments(value: str) -> str:
    cleaned = value
    for marker in (
        "do departamento ",
        "da area ",
        "da area de ",
        "do setor ",
        "da equipe ",
        "do gestor ",
        "da gestora ",
        "do manager ",
        "da lider ",
        "da lideranca ",
    ):
        if marker in cleaned:
            cleaned = cleaned.split(marker, 1)[0].strip()
    return cleaned.strip()


def _parse_date_range(raw: str) -> tuple[date | None, date | None]:
    raw_lower = (raw or "").lower()
    match = re.search(r"\bentre\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)\s+e\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)\b", raw_lower)
    if not match:
        match = re.search(r"\bde\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)\s+a\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)\b", raw_lower)
    if not match:
        return None, None
    start = _parse_reference_date(match.group(1))
    end = _parse_reference_date(match.group(2))
    if end < start:
        start, end = end, start
    return start, end


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    last_day = monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    shifted = (year * 12 + (month - 1)) + offset
    return shifted // 12, (shifted % 12) + 1


def _current_week_bounds(reference: date) -> tuple[date, date]:
    start = reference - timedelta(days=reference.weekday())
    end = start + timedelta(days=6)
    return start, end


def _contains_any(raw: str, options: tuple[str, ...]) -> bool:
    return any(option in raw for option in options)


def _resolve_period(raw: str, normalized: str) -> dict[str, Any]:
    today = date.today()
    date_from, date_to = _parse_date_range(raw)
    if date_from and date_to:
        return {"mode": "range", "date_from": date_from, "date_to": date_to}

    if _contains_any(raw, ("essa semana", "nesta semana", "desessa semana")):
        date_from, date_to = _current_week_bounds(today)
        return {"mode": "week", "date_from": date_from, "date_to": date_to}

    if _contains_any(raw, ("esse mes", "esse mês", "desse mes", "desse mês", "neste mes", "neste mês")):
        date_from, date_to = _month_bounds(today.year, today.month)
        return {"mode": "month_range", "month": today.month, "year": today.year, "date_from": date_from, "date_to": date_to}

    if _contains_any(raw, ("mes que vem", "mês que vem", "proximo mes", "próximo mês", "mes seguinte", "mês seguinte")):
        year, month = _shift_month(today.year, today.month, 1)
        date_from, date_to = _month_bounds(year, month)
        return {"mode": "month_range", "month": month, "year": year, "date_from": date_from, "date_to": date_to}

    if _contains_any(raw, ("mes passado", "mês passado", "ultimo mes", "último mês", "mes anterior", "mês anterior")):
        year, month = _shift_month(today.year, today.month, -1)
        date_from, date_to = _month_bounds(year, month)
        return {"mode": "month_range", "month": month, "year": year, "date_from": date_from, "date_to": date_to}

    if any(nome in normalized for nome in MESES):
        month, year = _parse_month_year(raw)
        date_from, date_to = _month_bounds(year, month)
        return {"mode": "month_range", "month": month, "year": year, "date_from": date_from, "date_to": date_to}

    reference_date = _parse_reference_date(raw)
    return {"mode": "date", "date": reference_date}


def _is_future_only_request(raw: str) -> bool:
    return _contains_any(
        raw,
        (
            "ainda",
            "falta",
            "faltam",
            "vai sair",
            "vai voltar",
            "so volta",
            "só volta",
            "ainda vai sair",
            "ainda volta",
            "resta voltar",
            "restam voltar",
        ),
    )


def _apply_period_filter(queryset, *, field_name: str, raw: str, normalized: str):
    period = _resolve_period(raw, normalized)
    if period["mode"] == "date":
        queryset = queryset.filter(**{field_name: period["date"]})
    else:
        queryset = queryset.filter(**{f"{field_name}__gte": period["date_from"], f"{field_name}__lte": period["date_to"]})
        if _is_future_only_request(raw):
            today = date.today()
            lower_bound = today if today > period["date_from"] else period["date_from"]
            queryset = queryset.filter(**{f"{field_name}__gte": lower_bound})
            period["remaining_from"] = lower_bound
    return queryset, period


def _apply_cross_period_hint(queryset, *, opposite_field: str, raw: str):
    today = date.today()
    hint = None
    if _contains_any(raw, ("saiu mes passado", "saiu mês passado", "saíram mes passado", "saíram mês passado")):
        year, month = _shift_month(today.year, today.month, -1)
        date_from, date_to = _month_bounds(year, month)
        queryset = queryset.filter(**{f"{opposite_field}__gte": date_from, f"{opposite_field}__lte": date_to})
        hint = f"filtrando quem saiu em {month:02d}/{year}"
    if _contains_any(raw, ("volta mes que vem", "volta mês que vem", "retorna mes que vem", "retorna mês que vem")):
        year, month = _shift_month(today.year, today.month, 1)
        date_from, date_to = _month_bounds(year, month)
        queryset = queryset.filter(**{f"{opposite_field}__gte": date_from, f"{opposite_field}__lte": date_to})
        hint = f"filtrando quem saiu para retornar em {month:02d}/{year}"
    return queryset, hint


def _apply_people_filters(queryset, *, department: str, manager: str):
    if department:
        queryset = queryset.filter(colaborador__departamento__icontains=department)
    if manager:
        queryset = queryset.filter(colaborador__gestor__icontains=manager)
    return queryset


def _resolve_people_filters(filters: dict[str, str]) -> tuple[str, str]:
    normalized = filters["normalized"]
    department = filters["department"] or _infer_text_filter(normalized, ("do departamento ", "da area ", "da area de ", "do setor ", "da equipe "))
    manager = filters["manager"] or _infer_text_filter(normalized, ("do gestor ", "da gestora ", "do manager ", "da lider ", "da lideranca "))
    department = _strip_known_segments(department)
    manager = _strip_known_segments(manager)
    return department, manager


class ListarCapacidadesTool(BaseTool):
    name = "listar_capacidades"
    description = "Lista o que o agente consegue fazer, substituindo o menu fixo do WhatsApp."
    capability_group = "Ajuda"
    capability_examples = ["o que voce faz?", "menu", "ajuda"]

    def __init__(self, tools_provider=None) -> None:
        self.tools_provider = tools_provider

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        tools = self.tools_provider() if callable(self.tools_provider) else []
        grouped: dict[str, dict[str, Any]] = {}
        total_tools = 0
        confirmation_tools: list[str] = []
        for tool in tools:
            if tool.get("name") == self.name:
                continue
            total_tools += 1
            group = tool.get("capability_group") or "Geral"
            entry = grouped.setdefault(
                group,
                {
                    "name": group,
                    "examples": [],
                    "tools": [],
                    "requires_confirmation_count": 0,
                },
            )
            entry["tools"].append(tool["name"])
            if tool.get("requires_confirmation"):
                entry["requires_confirmation_count"] += 1
                confirmation_tools.append(tool["name"])
            for example in tool.get("capability_examples") or []:
                if example not in entry["examples"]:
                    entry["examples"].append(example)
        return {
            "tool": self.name,
            "success": True,
            "capabilities": sorted(list(grouped.values()), key=lambda item: item["name"]),
            "tool_count": total_tools,
            "confirmation_tools": sorted(confirmation_tools),
        }


class ListarSaidasFeriasTool(BaseTool):
    name = "listar_saidas_ferias"
    description = "Lista colaboradores que iniciam ferias em uma data ou mes."
    capability_group = "Ferias"
    capability_examples = ["quem sai de ferias hoje?", "quem sai em maio no financeiro?"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        filters = _extract_vacation_filters(arguments)
        department, manager = _resolve_people_filters(filters)
        normalized = filters["normalized"]
        queryset = Ferias.objects.select_related("colaborador").order_by("colaborador__nome")
        queryset, period = _apply_period_filter(queryset, field_name="data_saida", raw=filters["raw"], normalized=normalized)
        queryset = _apply_people_filters(queryset, department=department, manager=manager)
        items = [_serialize_vacation_item(item) for item in queryset]
        return {"tool": self.name, "success": True, **period, "department": department, "manager": manager, "items": items, "count": len(items)}


class ListarRetornosFeriasTool(BaseTool):
    name = "listar_retornos_ferias"
    description = "Lista colaboradores que retornam de ferias em uma data ou mes."
    capability_group = "Ferias"
    capability_examples = ["quem volta amanha?", "retornos de maio do gestor Carlos"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        filters = _extract_vacation_filters(arguments)
        department, manager = _resolve_people_filters(filters)
        normalized = filters["normalized"]
        queryset = Ferias.objects.select_related("colaborador").order_by("colaborador__nome")
        queryset, period = _apply_period_filter(queryset, field_name="data_retorno", raw=filters["raw"], normalized=normalized)
        queryset, cross_period_hint = _apply_cross_period_hint(queryset, opposite_field="data_saida", raw=filters["raw"])
        queryset = _apply_people_filters(queryset, department=department, manager=manager)
        items = [_serialize_vacation_item(item) for item in queryset]
        return {"tool": self.name, "success": True, **period, "department": department, "manager": manager, "saida_periodo_anterior": cross_period_hint, "items": items, "count": len(items)}


class ListarAusentesFeriasTool(BaseTool):
    name = "listar_ausentes_ferias"
    description = "Lista colaboradores que estao de ferias em uma data."
    capability_group = "Ferias"
    capability_examples = ["quem esta de ferias agora?", "ausentes hoje do financeiro"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        filters = _extract_vacation_filters(arguments)
        department, manager = _resolve_people_filters(filters)
        reference_date = _parse_reference_date(filters["raw"])
        queryset = Ferias.objects.filter(data_saida__lte=reference_date, data_retorno__gte=reference_date).select_related("colaborador").order_by("colaborador__nome")
        queryset = _apply_people_filters(queryset, department=department, manager=manager)
        items = [_serialize_vacation_item(item) for item in queryset]
        return {"tool": self.name, "success": True, "date": reference_date, "department": department, "manager": manager, "items": items, "count": len(items)}


class ConsultarFeriasColaboradorTool(BaseTool):
    name = "consultar_ferias_colaborador"
    description = "Consulta quando um colaborador sai ou volta de ferias."
    capability_group = "Ferias"
    capability_examples = [
        "Gabriel Vinicius Caetano volta de ferias quando?",
        "quando o Gabriel Vinicius Caetano sai de ferias?",
    ]

    def __init__(self, *, queries: BotQueryService | None = None) -> None:
        self.queries = queries or BotQueryService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        raw_text = str(arguments.get("original_text") or arguments.get("query") or arguments.get("term") or "").strip()
        term = self._extract_term(str(arguments.get("term") or raw_text).strip())
        if not term:
            return {"tool": self.name, "success": False, "message": "Informe o nome do colaborador para consultar ferias."}

        colaborador, candidates, resolution_status = _resolve_collaborator(term, self.queries)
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

        direction = self._direction(arguments, raw_text)
        queryset = Ferias.objects.filter(colaborador=colaborador).select_related("colaborador")
        selected = self._select_vacation(queryset, direction)
        if selected is None:
            return {
                "tool": self.name,
                "success": False,
                "term": term,
                "direction": direction,
                "colaborador": {"nome": colaborador.nome, "email": colaborador.email, "login_ad": colaborador.login_ad},
                "message": f"Nao encontrei ferias cadastradas para {colaborador.nome}.",
            }

        return {
            "tool": self.name,
            "success": True,
            "term": term,
            "direction": direction,
            "colaborador": {"nome": colaborador.nome, "email": colaborador.email, "login_ad": colaborador.login_ad},
            "ferias": _serialize_vacation_item(selected),
        }

    def _select_vacation(self, queryset, direction: str):
        today = date.today()
        if direction == "retorno":
            next_item = queryset.filter(data_retorno__gte=today).order_by("data_retorno", "data_saida").first()
            return next_item or queryset.order_by("-data_retorno", "-data_saida").first()
        if direction == "saida":
            next_item = queryset.filter(data_saida__gte=today).order_by("data_saida", "data_retorno").first()
            return next_item or queryset.order_by("-data_saida", "-data_retorno").first()
        current_or_next = queryset.filter(data_retorno__gte=today).order_by("data_saida", "data_retorno").first()
        return current_or_next or queryset.order_by("-data_saida", "-data_retorno").first()

    def _direction(self, arguments: dict[str, Any], raw_text: str) -> str:
        explicit = str(arguments.get("direction") or arguments.get("tipo") or "").strip().lower()
        if explicit in {"saida", "retorno", "ambos"}:
            return explicit
        normalized = _normalize_person_text(raw_text)
        if any(term in normalized for term in ("volta", "retorna", "retorno", "voltando")):
            return "retorno"
        if any(term in normalized for term in ("sai", "saiu", "saida", "inicia", "inicio", "comeca", "começa")):
            return "saida"
        return "ambos"

    def _extract_term(self, raw: str) -> str:
        value = " ".join((raw or "").strip().split())
        patterns = [
            r"^quando\s+o\s+",
            r"^quando\s+a\s+",
            r"^quando\s+",
            r"\s+volta\s+de\s+ferias(?:\s+quando)?\??$",
            r"\s+volta\s+de\s+férias(?:\s+quando)?\??$",
            r"\s+retorna\s+de\s+ferias(?:\s+quando)?\??$",
            r"\s+retorna\s+de\s+férias(?:\s+quando)?\??$",
            r"\s+sai\s+de\s+ferias(?:\s+quando)?\??$",
            r"\s+sai\s+de\s+férias(?:\s+quando)?\??$",
            r"\s+saiu\s+de\s+ferias(?:\s+quando)?\??$",
            r"\s+saiu\s+de\s+férias(?:\s+quando)?\??$",
            r"\s+entra\s+de\s+ferias\??$",
            r"\s+entra\s+de\s+férias\??$",
            r"\?$",
        ]
        for pattern in patterns:
            value = re.sub(pattern, " ", value, flags=re.IGNORECASE).strip()
        return " ".join(value.split())


class ResumirFeriasPeriodoTool(BaseTool):
    name = "resumir_ferias_periodo"
    description = "Resume as ferias de um mes com totais e impacto por departamento."
    capability_group = "Ferias"
    capability_examples = ["resumo de ferias de maio", "quantas saidas esse mes?"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.reports.services import ReportService

        raw = str(arguments.get("period") or arguments.get("query") or arguments.get("original_text") or "")
        month, year = _parse_month_year(raw)
        service = ReportService()
        summary = service.get_period_summary(month=month, year=year)
        department = service.get_department_impact_data(month=month, year=year)
        return {"tool": self.name, "success": True, "month": month, "year": year, "summary": summary, "department_impact": department}
