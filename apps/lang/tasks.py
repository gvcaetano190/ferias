from __future__ import annotations

import logging
from threading import Thread

logger = logging.getLogger(__name__)


def run_memory_postprocess(
    *,
    user_key: str,
    session_key: str,
    user_input: str,
    final_answer: str,
    route: str,
    tool_calls: list[dict] | None = None,
    model: str | None = None,
) -> dict:
    from apps.lang.memory.agent import MemoryAgent

    return MemoryAgent().process_interaction(
        user_key=user_key,
        session_key=session_key,
        user_input=user_input,
        final_answer=final_answer,
        route=route,
        tool_calls=tool_calls or [],
        model=model,
    )


def enqueue_memory_postprocess(**kwargs) -> str:
    try:
        from django_q.tasks import async_task

        task_id = async_task("apps.lang.tasks.run_memory_postprocess", **kwargs)
        return f"django_q:{task_id}"
    except Exception as exc:
        logger.warning("[Lang Tasks] Fallback para thread local no postprocess de memória: %s", exc)

        thread = Thread(
            target=run_memory_postprocess,
            kwargs=kwargs,
            daemon=True,
            name="lang-memory-postprocess",
        )
        thread.start()
        return "thread:local"

def _build_block_digest(today):
    from apps.block.models import BlockProcessing

    processings = list(
        BlockProcessing.objects.filter(
            executado_em__date=today,
            acao__in=["BLOQUEIO", "DESBLOQUEIO"],
        ).order_by("executado_em", "id")
    )

    return {
        "bloqueados": [
            processing.usuario_ad or str(processing.colaborador_id)
            for processing in processings
            if processing.acao == "BLOQUEIO" and processing.resultado == "SUCESSO"
        ],
        "desbloqueados": [
            processing.usuario_ad or str(processing.colaborador_id)
            for processing in processings
            if processing.acao == "DESBLOQUEIO" and processing.resultado == "SUCESSO"
        ],
        "erros": [
            f"{processing.usuario_ad or processing.colaborador_id}: {processing.mensagem or 'Erro sem detalhe.'}"
            for processing in processings
            if processing.resultado == "ERRO"
        ],
    }


def send_daily_summary(notify: bool = True) -> dict:
    from django.conf import settings
    from django.utils import timezone
    logger.info("[Lang Tasks] Iniciando envio do Bom Dia Operacional...")

    from apps.lang.bot_queries import BotQueryService
    from apps.lang.whatsapp_service import LangWhatsappService

    queries = BotQueryService()
    saidas = queries.saidas_hoje()
    retornos = queries.retornos_hoje()
    block_digest = _build_block_digest(timezone.localdate())

    msg = "🌤️ *Bom dia!*\n\n"

    if block_digest["desbloqueados"]:
        msg += "🟢 *Liberados:*\n"
        for username in block_digest["desbloqueados"]:
            msg += f"• {username}\n"
    else:
        msg += "🟢 *Liberados:*\n• Nenhum\n"

    msg += "\n"

    if block_digest["bloqueados"]:
        msg += "🔴 *Bloqueados:*\n"
        for username in block_digest["bloqueados"]:
            msg += f"• {username}\n"
    else:
        msg += "🔴 *Bloqueados:*\n• Nenhum\n"

    if block_digest["erros"]:
        msg += "\n⚠️ *Erros no block:*\n"
        for detail in block_digest["erros"][:10]:
            msg += f"• {detail}\n"

    allowed_group = getattr(settings, "BOT_ALLOWED_GROUP", "")

    if notify and allowed_group:
        whatsapp = LangWhatsappService()
        whatsapp._send_text(reply_to=allowed_group, text=msg)
        logger.info("[Lang Tasks] Bom dia enviado para o grupo: %s", allowed_group)
    elif notify:
        logger.warning("[Lang Tasks] BOT_ALLOWED_GROUP nao esta configurado. Nao foi possivel enviar o Bom Dia.")

    return {
        "status": "sucesso",
        "saidas_count": len(saidas),
        "retornos_count": len(retornos),
        "bloqueados_count": len(block_digest["bloqueados"]),
        "desbloqueados_count": len(block_digest["desbloqueados"]),
        "erros_block_count": len(block_digest["erros"]),
        "notified_group": allowed_group if notify else None,
    }
