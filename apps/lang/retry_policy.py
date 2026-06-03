from __future__ import annotations

from apps.lang.models import LangInboundMessage


class LangRetryPolicy:
    MAX_AUTO_RETRIES = 2
    RETRYABLE_STATUSES = {
        LangInboundMessage.STATUS_FAILED,
        LangInboundMessage.STATUS_IGNORED,
    }
    CANCELABLE_STATUSES = {
        LangInboundMessage.STATUS_PENDING,
        LangInboundMessage.STATUS_PROCESSING,
        LangInboundMessage.STATUS_WAITING_CONFIRMATION,
    }

    @classmethod
    def can_retry(cls, message: LangInboundMessage) -> bool:
        return message.status in cls.RETRYABLE_STATUSES

    @classmethod
    def can_cancel(cls, message: LangInboundMessage) -> bool:
        return message.status in cls.CANCELABLE_STATUSES

    @classmethod
    def can_auto_retry(cls, *, error_message: str, attempt_count: int) -> bool:
        error_kind = cls.classify_error(error_message).get("kind")
        return error_kind == "transient" and attempt_count < cls.MAX_AUTO_RETRIES

    @classmethod
    def classify_error(cls, error_message: str) -> dict[str, str]:
        lowered = (error_message or "").lower()
        if not lowered:
            return {"kind": "", "label": "", "tone": "slate"}
        if any(term in lowered for term in ("timeout", "tempor", "connection", "conex", "retry", "instantes")):
            return {"kind": "transient", "label": "temporario", "tone": "amber"}
        if any(term in lowered for term in ("config", "credential", "apikey", "api key", "não configurado", "nao configurado")):
            return {"kind": "configuration", "label": "configuracao", "tone": "blue"}
        if any(term in lowered for term in ("permiss", "não permitida", "nao permitida", "forbidden", "unauthorized")):
            return {"kind": "permission", "label": "permissao", "tone": "rose"}
        return {"kind": "definitive", "label": "definitivo", "tone": "rose"}
