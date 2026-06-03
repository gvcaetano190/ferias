from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from .config import DocumentToolSettings


MAX_LOG_STRING = 2_000


def novo_request_id() -> str:
    return uuid4().hex


def registrar_auditoria(settings: DocumentToolSettings, event: dict[str, Any]) -> Path:
    settings.audit_root.mkdir(parents=True, exist_ok=True)
    log_path = settings.audit_root / f"document_tools-{datetime.now(UTC).date().isoformat()}.jsonl"
    payload = {
        "event_id": uuid4().hex,
        "timestamp": datetime.now(UTC).isoformat(),
        **_sanitize(event),
    }
    with log_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    return log_path


def resumir_payload(value: Any) -> Any:
    return _sanitize(value)


def resumir_resultado(result: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "status",
        "arquivo_saida",
        "formato",
        "valido",
        "arquivo",
        "paginas",
        "paginas_em_branco",
        "total",
        "bloco_ativos",
    )
    return {key: _sanitize(result[key]) for key in keys if key in result}


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _sanitize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, str):
        if len(value) > MAX_LOG_STRING:
            return f"{value[:MAX_LOG_STRING]}...[truncado]"
        return value
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)
