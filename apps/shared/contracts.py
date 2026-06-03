from __future__ import annotations

from typing import Protocol


class TaskStatusNotifier(Protocol):
    def notify_task_status(
        self,
        *,
        task_key: str,
        task_label: str,
        status: str,
        summary: str,
        details: list[str] | None = None,
        only_on_error: bool = False,
    ) -> object | None: ...


class OperationalDivergenceNotifier(Protocol):
    def notify_operational_divergence(
        self,
        *,
        collaborator_id: int,
        collaborator_name: str,
        usuario_ad: str,
        email: str,
        system_name: str,
        initial_action: str,
        sheet_status: str,
        real_status: str,
        internal_status_after_sync: str,
        vpn_sheet_status: str = "",
        vpn_real_status: str = "",
        vpn_internal_status_after_sync: str = "",
        vpn_changed: bool = False,
        data_saida=None,
        data_retorno=None,
        details: dict | None = None,
    ) -> tuple[object, object | None]: ...


class SpreadsheetStatusWriteback(Protocol):
    def atualizar_status(
        self,
        nome_colaborador: str,
        atualizacoes: dict[str, str],
        mes_ref: int | None = None,
        ano_ref: int | None = None,
        email: str = "",
        login_ad: str = "",
    ) -> bool: ...


class NotificationGateway(TaskStatusNotifier, OperationalDivergenceNotifier, Protocol):
    pass
