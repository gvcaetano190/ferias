"""
Tarefas agendadas do Bot.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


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
    """
    Gera e envia o "Bom dia" operacional no grupo do WhatsApp.
    """
    logger.info("[Bot Tasks] Iniciando envio do Bom Dia Operacional...")

    from apps.bot.queries import BotQueryService
    from apps.bot.services import BotService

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
        bot = BotService()
        bot._reply_text(allowed_group, msg)
        logger.info("[Bot Tasks] Bom dia enviado para o grupo: %s", allowed_group)
    elif notify:
        logger.warning("[Bot Tasks] BOT_ALLOWED_GROUP nao esta configurado. Nao foi possivel enviar o Bom Dia.")

    return {
        "status": "sucesso",
        "saidas_count": len(saidas),
        "retornos_count": len(retornos),
        "bloqueados_count": len(block_digest["bloqueados"]),
        "desbloqueados_count": len(block_digest["desbloqueados"]),
        "erros_block_count": len(block_digest["erros"]),
        "notified_group": allowed_group if notify else None,
    }


def setup_daily_summary_schedule() -> None:
    """
    Configura o agendamento no Django-Q para rodar o "Bom dia" diariamente.
    """
    try:
        from django_q.models import Schedule

        Schedule.objects.update_or_create(
            name="Bom Dia Operacional do Bot",
            defaults={
                "func": "apps.bot.tasks.send_daily_summary",
                "schedule_type": Schedule.DAILY,
                "repeats": -1,
            },
        )
        logger.info("[Bot Tasks] Schedule do Bom Dia configurado com sucesso (diario). Ajuste a hora no painel.")
    except Exception as exc:
        logger.exception("[Bot Tasks] Erro ao configurar agenda do Bom Dia: %s", exc)
