from __future__ import annotations

from datetime import date
import re
from typing import Any

from apps.lang.tools.base import (
    BaseTool,
    ToolContext,
    MESES,
    _normalize_person_text,
    _parse_month_year,
    _parse_reference_date,
    _serialize_vacation_item,
)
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
    normalized = _normalize_person_text(raw)
    match = re.search(r"\bentre\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)\s+e\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)\b", normalized)
    if not match:
        match = re.search(r"\bde\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)\s+a\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)\b", normalized)
    if not match:
        return None, None
    start = _parse_reference_date(match.group(1))
    end = _parse_reference_date(match.group(2))
    if end < start:
        start, end = end, start
    return start, end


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
        date_from, date_to = _parse_date_range(filters["raw"])
        if date_from and date_to:
            queryset = queryset.filter(data_saida__gte=date_from, data_saida__lte=date_to)
            period = {"mode": "range", "date_from": date_from, "date_to": date_to}
        elif any(nome in normalized for nome in MESES):
            month, year = _parse_month_year(filters["raw"])
            queryset = queryset.filter(data_saida__month=month, data_saida__year=year)
            period = {"mode": "month", "month": month, "year": year}
        else:
            reference_date = _parse_reference_date(filters["raw"])
            queryset = queryset.filter(data_saida=reference_date)
            period = {"mode": "date", "date": reference_date}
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
        date_from, date_to = _parse_date_range(filters["raw"])
        if date_from and date_to:
            queryset = queryset.filter(data_retorno__gte=date_from, data_retorno__lte=date_to)
            period = {"mode": "range", "date_from": date_from, "date_to": date_to}
        elif any(nome in normalized for nome in MESES):
            month, year = _parse_month_year(filters["raw"])
            queryset = queryset.filter(data_retorno__month=month, data_retorno__year=year)
            period = {"mode": "month", "month": month, "year": year}
        else:
            reference_date = _parse_reference_date(filters["raw"])
            queryset = queryset.filter(data_retorno=reference_date)
            period = {"mode": "date", "date": reference_date}
        queryset = _apply_people_filters(queryset, department=department, manager=manager)
        items = [_serialize_vacation_item(item) for item in queryset]
        return {"tool": self.name, "success": True, **period, "department": department, "manager": manager, "items": items, "count": len(items)}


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
