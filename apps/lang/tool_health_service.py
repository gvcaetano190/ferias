from __future__ import annotations

import logging
from django.conf import settings

logger = logging.getLogger(__name__)


class ToolHealthException(Exception):
    """Exceção levantada quando uma integração externa vital falha no healthcheck."""
    pass


class ToolHealthService:
    """
    Serviço responsável por validar se os sistemas externos estão operacionais
    antes de permitir que o agente tente executar tools que dependem deles.
    """

    @classmethod
    def check_totvs(cls) -> bool:
        """Verifica se as credenciais do TOTVS estão configuradas."""
        try:
            return bool(getattr(settings, "TOTVS_USERNAME", "") and getattr(settings, "TOTVS_PASSWORD", ""))
        except Exception as exc:
            logger.warning("[Tool Health] Falha ao verificar configuração TOTVS: %s", exc)
            return False

    @classmethod
    def check_kanbanize(cls) -> bool:
        """Verifica se a integração Businessmap (Kanbanize) está configurada."""
        try:
            from apps.core.models import OperationalSettings

            settings_obj = OperationalSettings.get_solo()
            return bool(
                settings_obj.kanbanize_base_url
                and settings_obj.kanbanize_api_key
                and settings_obj.kanbanize_board_id
            )
        except Exception as exc:
            logger.warning("[Tool Health] Falha ao verificar Kanbanize: %s", exc)
            return False

    @classmethod
    def validate_for_tool(cls, tool_name: str) -> None:
        """
        Valida a saúde das integrações necessárias para uma tool.
        Levanta ToolHealthException se uma integração vital estiver fora do ar.
        """
        # Mapeamento estático de dependências
        dependencies = {
            "alterar_status_totvs": [("TOTVS", cls.check_totvs)],
            "sincronizar_planilha": [("TOTVS", cls.check_totvs)],
            "registrar_chegada_kanbanize": [("KANBANIZE", cls.check_kanbanize)],
            "adiar_alerta_kanbanize": [("KANBANIZE", cls.check_kanbanize)],
            "consultar_alertas_kanbanize": [("KANBANIZE", cls.check_kanbanize)],
        }

        checks = dependencies.get(tool_name)
        if not checks:
            return

        for system_name, check_func in checks:
            is_healthy = check_func()
            if not is_healthy:
                raise ToolHealthException(
                    f"A execução da ferramenta '{tool_name}' foi cancelada porque o "
                    f"sistema integrado ({system_name}) não está respondendo no momento."
                )
