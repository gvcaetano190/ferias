from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import Any
import unicodedata

from apps.bot.queries import BotQueryService
from apps.people.models import Colaborador
from django.db.models import Q

MESES = {
    "janeiro": 1, "jan": 1,
    "fevereiro": 2, "fev": 2,
    "marco": 3, "mar": 3,
    "abril": 4, "abr": 4,
    "maio": 5, "mai": 5,
    "junho": 6, "jun": 6,
    "julho": 7, "jul": 7,
    "agosto": 8, "ago": 8,
    "setembro": 9, "set": 9,
    "outubro": 10, "out": 10,
    "novembro": 11, "nov": 11,
    "dezembro": 12, "dez": 12,
}


@dataclass
class ToolContext:
    user_key: str = "terminal"
    session_key: str = ""


class BaseTool:
    name: str = ""
    description: str = ""
    capability_group: str = "Geral"
    capability_examples: list[str] = []
    requires_confirmation: bool = False

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        raise NotImplementedError

    def metadata(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "capability_group": self.capability_group,
            "capability_examples": list(self.capability_examples),
            "requires_confirmation": self.requires_confirmation,
        }


def _normalize_person_text(value: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    return " ".join(ascii_value.lower().split())


def _score_candidate(term: str, candidate: Colaborador) -> int:
    normalized_term = _normalize_person_text(term)
    tokens = [token for token in normalized_term.split() if len(token) >= 2]
    haystack = _normalize_person_text(f"{candidate.nome} {candidate.email or ''} {candidate.login_ad or ''}")
    score = 0
    for token in tokens:
        if token in haystack:
            score += 3
    if normalized_term and normalized_term in haystack:
        score += 10
    return score


def _find_collaborator_candidates(term: str, *, limit: int = 5) -> list[Colaborador]:
    normalized_term = _normalize_person_text(term)
    tokens = [token for token in normalized_term.split() if len(token) >= 2]
    if not tokens:
        return []

    query = Q()
    for token in tokens:
        query |= Q(nome__icontains=token) | Q(email__icontains=token) | Q(login_ad__icontains=token)
    candidates = list(Colaborador.objects.filter(query).order_by("nome")[:50])
    scored: list[tuple[int, Colaborador]] = []
    for candidate in candidates:
        score = _score_candidate(term, candidate)
        if score > 0:
            scored.append((score, candidate))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [candidate for _, candidate in scored[:limit]]


def _resolve_collaborator(term: str, queries: BotQueryService) -> tuple[Colaborador | None, list[Colaborador], str]:
    candidates = _find_collaborator_candidates(term)
    normalized_term = _normalize_person_text(term)
    strong_matches = []
    for candidate in candidates:
        haystack = _normalize_person_text(f"{candidate.nome} {candidate.email or ''} {candidate.login_ad or ''}")
        if normalized_term and normalized_term in haystack:
            strong_matches.append(candidate)
    if len(strong_matches) == 1:
        return strong_matches[0], strong_matches, ""
    if len(candidates) == 1:
        return candidates[0], candidates, ""
    if len(candidates) > 1:
        return None, candidates, "multiple"

    collaborator = queries.localizar_colaborador(term)
    if collaborator:
        return collaborator, [collaborator], ""
    return None, [], "none"


def _parse_reference_date(value: str) -> date:
    normalized = _normalize_person_text(value)
    today = date.today()
    if not normalized or "hoje" in normalized or "hj" in normalized:
        return today
    if "amanha" in normalized:
        return today + timedelta(days=1)
    match = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", normalized)
    if match:
        day = int(match.group(1))
        month = int(match.group(2))
        year = int(match.group(3)) if match.group(3) else today.year
        return date(year, month, day)
    return today


def _parse_month_year(value: str) -> tuple[int, int]:
    normalized = _normalize_person_text(value)
    today = date.today()
    for nome, numero in MESES.items():
        if nome in normalized:
            match = re.search(rf"{nome}\s+(\d{{4}})", normalized)
            year = int(match.group(1)) if match else today.year
            return numero, year
    match = re.search(r"\b(\d{1,2})(?:/(\d{4}))?\b", normalized)
    if match:
        month = int(match.group(1))
        year = int(match.group(2)) if match.group(2) else today.year
        if 1 <= month <= 12:
            return month, year
    return today.month, today.year


def _serialize_vacation_item(ferias) -> dict[str, Any]:
    colaborador = ferias.colaborador
    return {
        "nome": colaborador.nome,
        "email": colaborador.email,
        "login_ad": colaborador.login_ad,
        "departamento": colaborador.departamento or "-",
        "gestor": colaborador.gestor or "-",
        "data_saida": ferias.data_saida,
        "data_retorno": ferias.data_retorno,
    }
