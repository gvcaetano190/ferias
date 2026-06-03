from __future__ import annotations

import logging

from django.conf import settings
from django.db import DatabaseError, OperationalError
from django.utils import timezone

from apps.lang.models import LangInboundMessage, LangSessionState

logger = logging.getLogger(__name__)
_QUEUE_CLEARED = False


def clear_whatsapp_runtime_queue(reason: str = "Fila cancelada ao iniciar o servidor.") -> int:
    """Cancela mensagens antigas que poderiam ser enviadas ao subir o servidor."""
    now = timezone.now()
    try:
        updated = LangInboundMessage.objects.filter(
            channel="whatsapp",
            status__in=[
                LangInboundMessage.STATUS_PENDING,
                LangInboundMessage.STATUS_PROCESSING,
            ],
        ).update(
            status=LangInboundMessage.STATUS_CANCELLED,
            error_message=reason,
            processed_at=now,
            updated_at=now,
        )
        LangSessionState.objects.filter(is_active=True).update(is_active=False)
    except (DatabaseError, OperationalError) as exc:
        logger.debug("[Lang WhatsApp] Nao foi possivel limpar fila no startup: %s", exc)
        return 0

    if updated:
        logger.warning("[Lang WhatsApp] %d mensagem(ns) pendente(s) cancelada(s) no startup.", updated)
    return updated


def clear_whatsapp_runtime_queue_once(**_kwargs) -> None:
    global _QUEUE_CLEARED
    if _QUEUE_CLEARED or not getattr(settings, "LANG_WHATSAPP_CLEAR_QUEUE_ON_START", True):
        return

    _QUEUE_CLEARED = True
    clear_whatsapp_runtime_queue()
