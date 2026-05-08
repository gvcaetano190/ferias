from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class ProviderSendResult:
    success: bool
    message: str
    status_code: int | None = None
    response_payload: dict | None = None


class BaseNotificationProvider:
    def send_text(
        self,
        *,
        destination: str,
        text: str,
        mentioned: list[str] | None = None,
    ) -> ProviderSendResult:
        raise NotImplementedError

    def send_file(
        self,
        *,
        destination: str,
        file_bytes: bytes,
        file_name: str,
        caption: str = "",
        mime_type: str = "application/octet-stream",
    ) -> ProviderSendResult:
        raise NotImplementedError

