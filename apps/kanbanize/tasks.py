"""
Tarefas agendadas do Kanbanize.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def run_overdue_return_alerts(notify: bool = True) -> dict:
    logger.info("[Kanbanize Tasks] Iniciando verificação de devoluções pendentes...")

    from apps.kanbanize.services import KanbanizeOverdueReturnAlertService

    return KanbanizeOverdueReturnAlertService().run(notify=notify)


def setup_overdue_return_alert_schedule() -> None:
    """
    Configura o agendamento diário da verificação de devoluções pendentes.
    """
    try:
        from django_q.models import Schedule

        Schedule.objects.update_or_create(
            name="Kanbanize - Alertas de Devolução Pendente",
            defaults={
                "func": "apps.kanbanize.tasks.run_overdue_return_alerts",
                "schedule_type": Schedule.DAILY,
                "repeats": -1,
            },
        )
        logger.info("[Kanbanize Tasks] Schedule de alerta configurado com sucesso (diário). Ajuste a hora no painel.")
    except Exception as exc:
        logger.exception("[Kanbanize Tasks] Erro ao configurar agenda de alerta: %s", exc)
