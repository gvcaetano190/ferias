from __future__ import annotations

import logging
from pathlib import Path

from django.conf import settings

from apps.lang.langgraph_service import LangGraphService
from apps.lang.studio_runtime import LangStudioRuntimeService
from apps.notifications.services import NotificationService

logger = logging.getLogger(__name__)


class LangWhatsappService:
    """Adaptador do canal WhatsApp para o agente principal do Lang."""

    def __init__(self) -> None:
        self.lang = LangGraphService()
        self.notifications = NotificationService()
        self.runtime = LangStudioRuntimeService()

    def handle(
        self,
        *,
        reply_to: str,
        text: str,
        user_key: str,
        session_key: str,
        sender_name: str = "",
        external_message_id: str = "",
    ) -> None:
        message = self.runtime.enqueue_message(
            text=text,
            user_key=user_key,
            session_key=session_key,
            channel="whatsapp",
            external_message_id=external_message_id,
            sender_name=sender_name,
            metadata={"reply_to": reply_to},
        )
        run = self.runtime.start_run(message=message)

        route_step = self.runtime.start_step(
            run=run,
            step_name="langgraph_invoke",
            step_order=1,
            payload={"channel": "whatsapp", "reply_to": reply_to},
        )

        try:
            self._send_presence_if_enabled(reply_to=reply_to)
            is_fast_path = self._is_fast_path_message(text)
            result = self.lang.ask_with_metadata(
                text,
                user_key=user_key,
                session_key=session_key,
                profile="normal",
                use_model_router=False if is_fast_path else getattr(settings, "LANG_WHATSAPP_USE_MODEL_ROUTER", True),
                use_memory_agent=False if is_fast_path else getattr(settings, "LANG_WHATSAPP_USE_MEMORY_AGENT", False),
            )
            tool_calls = result.get("tool_calls") or []
            first_tool_call = tool_calls[0] if tool_calls else {}
            tool_name = first_tool_call.get("tool") or first_tool_call.get("name") or ""
            final_text = result.get("text") or "Nao consegui gerar resposta."

            self.runtime.finish_step(
                step=route_step,
                payload={
                    "route_reason": result.get("route_reason") or "",
                    "tool_name": tool_name,
                },
            )
            self.runtime.complete_run(
                run=run,
                route_name="tool" if tool_name else "chat",
                tool_name=tool_name,
                response_text=final_text,
                metrics={"tool_calls": len(tool_calls)},
                waiting_confirmation=self._looks_like_confirmation_wait(tool_calls, final_text),
            )
            if tool_name:
                self.runtime.record_tool_audit(
                    user_key=user_key,
                    session_key=session_key,
                    tool_name=tool_name,
                    input_text=text,
                    requires_confirmation=self._looks_like_confirmation_wait(tool_calls, final_text),
                    confirmed=False,
                    arguments={"query": text},
                    result=first_tool_call,
                    message=message,
                    run=run,
                )

            self._send_result(reply_to=reply_to, result=result)
        except Exception as exc:
            logger.exception("[Lang WhatsApp] Erro ao processar mensagem: %s", exc)
            self.runtime.finish_step(
                step=route_step,
                status="FAILED",
                payload={"error": str(exc)},
            )
            self.runtime.fail_run(run=run, error_message=str(exc))
            self._send_text(reply_to=reply_to, text=f"Erro ao processar mensagem: {exc}")

    def _send_result(self, *, reply_to: str, result: dict) -> None:
        tool_calls = result.get("tool_calls") or []
        first_tool_call = tool_calls[0] if tool_calls else {}
        output_path = first_tool_call.get("output_path") or first_tool_call.get("downloaded_path")
        if output_path:
            path = Path(str(output_path))
            if path.exists() and path.is_file():
                suffix = path.suffix.lower()
                if suffix in {".jpg", ".jpeg", ".png"}:
                    with path.open("rb") as file_handle:
                        self._send_image(reply_to=reply_to, image_bytes=file_handle.read(), caption=result.get("text") or "")
                    return
                with path.open("rb") as file_handle:
                    self._send_file(
                        reply_to=reply_to,
                        file_bytes=file_handle.read(),
                        file_name=path.name,
                        caption=result.get("text") or "",
                    )
                return
        self._send_text(reply_to=reply_to, text=result.get("text") or "Sem resposta.")

    def _send_text(self, *, reply_to: str, text: str) -> None:
        provider = self._get_provider()
        if provider is None:
            logger.error("[Lang WhatsApp] Nenhum provider Evolution API ativo encontrado.")
            return
        provider.send_text(destination=reply_to, text=text)

    def _send_image(self, *, reply_to: str, image_bytes: bytes, caption: str = "") -> None:
        provider = self._get_provider()
        if provider is None:
            logger.error("[Lang WhatsApp] Nenhum provider Evolution API ativo encontrado.")
            return
        provider.send_image(destination=reply_to, image_bytes=image_bytes, caption=caption)

    def _send_file(self, *, reply_to: str, file_bytes: bytes, file_name: str, caption: str = "") -> None:
        provider = self._get_provider()
        if provider is None:
            logger.error("[Lang WhatsApp] Nenhum provider Evolution API ativo encontrado.")
            return
        provider.send_file(destination=reply_to, file_bytes=file_bytes, file_name=file_name, caption=caption)

    def _get_provider(self):
        config = self.notifications.get_default_enabled_provider()
        if config is None:
            return None
        return self.notifications.get_provider(config)

    def _send_presence_if_enabled(self, *, reply_to: str) -> None:
        if not getattr(settings, "LANG_WHATSAPP_SEND_PRESENCE", True):
            return
        provider = self._get_provider()
        if provider is None or not hasattr(provider, "send_presence"):
            return
        try:
            provider.send_presence(
                destination=reply_to,
                presence="composing",
                delay_ms=getattr(settings, "LANG_WHATSAPP_PRESENCE_DELAY_MS", 1500),
            )
        except Exception:
            logger.exception("[Lang WhatsApp] Falha ao enviar presence.")

    def _looks_like_confirmation_wait(self, tool_calls: list[dict], final_text: str) -> bool:
        first_tool_call = tool_calls[0] if tool_calls else {}
        if first_tool_call.get("needs_confirmation"):
            return True
        lowered = (final_text or "").lower()
        return "confirme" in lowered or "confirmacao" in lowered or "confirmação" in lowered

    def _is_fast_path_message(self, text: str) -> bool:
        normalized = " ".join((text or "").strip().lower().split())
        if normalized in {"oi", "ola", "olá", "menu", "ajuda", "help"}:
            return True
        return normalized in {"bom dia", "boa tarde", "boa noite"}
