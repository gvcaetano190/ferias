from __future__ import annotations

import logging

from django.conf import settings
from apps.lang.tools.base import ToolContext

logger = logging.getLogger(__name__)

# Tools that modify state and are critical, requiring both admin permissions and confirmation
SENSITIVE_TOOLS = {
    "alterar_status_totvs",
    "executar_fila_final_block",
    "sincronizar_planilha",
    "executar_verificacao_operacional",
}

# Tools that require confirmation before execution (can overlap with sensitive tools)
CONFIRMATION_TOOLS = {
    "alterar_colaborador",
    "criar_colaborador",
    "alterar_status_totvs",
    "executar_fila_final_block",
    "sincronizar_planilha",
    "executar_verificacao_operacional",
    "registrar_chegada_kanbanize",
    "adiar_alerta_kanbanize",
}


class ToolPolicyException(Exception):
    pass


class ToolPolicyService:
    def __init__(self) -> None:
        self.admins = self._load_admins()

    def _load_admins(self) -> set[str]:
        # Tries to load BOT_ADMINS from settings, fallback to empty if not configured
        bot_admins = getattr(settings, "BOT_ADMINS", "")
        if not bot_admins:
            return set()
        return {admin.strip() for admin in bot_admins.split(",") if admin.strip()}

    def is_permitted(self, tool_name: str, context: ToolContext) -> bool:
        if tool_name not in SENSITIVE_TOOLS:
            return True
            
        # Terminal execution is always allowed
        if context.user_key == "terminal":
            return True
            
        # User is in admin list
        if context.user_key in self.admins:
            return True
            
        logger.warning(f"[Security] Execution blocked: user {context.user_key} tried to execute sensitive tool '{tool_name}' without permission.")
        return False

    def requires_confirmation(self, tool_name: str) -> bool:
        return tool_name in CONFIRMATION_TOOLS

    def enforce_policy(self, tool_name: str, context: ToolContext) -> None:
        if not self.is_permitted(tool_name, context):
            raise ToolPolicyException(f"Ação não permitida: Você não tem permissão para executar '{tool_name}'.")
