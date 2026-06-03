from __future__ import annotations

from datetime import timedelta
import logging
import threading
from pathlib import Path
from time import perf_counter, sleep

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from apps.lang.graph.service import LangGraphService
from apps.lang.models import LangInboundMessage
from apps.lang.retry_policy import LangRetryPolicy
from apps.lang.tasks import enqueue_memory_postprocess
from apps.lang.whatsapp_cache_policy import WhatsappCachePolicy
from apps.lang.studio_runtime import LangStudioRuntimeService
from apps.lang.response_artifacts import LangResponseArtifact
from apps.notifications.services import NotificationService

logger = logging.getLogger(__name__)

_QUEUE_LOCK = threading.Lock()


class LangWhatsappService:
    """Adaptador do canal WhatsApp para o agente principal do Lang."""

    def __init__(self) -> None:
        self.lang = LangGraphService()
        self.notifications = NotificationService()
        self.runtime = LangStudioRuntimeService()
        self.cache_policy = WhatsappCachePolicy()

    def handle(
        self,
        *,
        reply_to: str,
        text: str,
        user_key: str,
        session_key: str,
        sender_name: str = "",
        external_message_id: str = "",
    ) -> LangInboundMessage | None:
        from django.core.cache import cache
        feedback_key = f"lang:awaiting_feedback:{user_key}"
        feedback_context = cache.get(feedback_key)
        if feedback_context:
            cache.delete(feedback_key)
            lowered = text.strip().lower()
            if lowered in {"sim", "não", "nao"}:
                from apps.lang.memory.agent import MemoryAgent
                MemoryAgent().store_memory(
                    user_key=user_key,
                    session_key=session_key,
                    content=f"Feedback '{text}' para a pergunta anterior: {feedback_context.get('query', '')}",
                    source="feedback_loop"
                )
                self._send_text(reply_to=reply_to, text="Obrigado pelo feedback! Registrei na minha memória.")
                return None

        existing = self._find_existing_external_message(external_message_id)
        if existing is not None:
            logger.info(
                "[Lang WhatsApp] Webhook duplicado ignorado: external_message_id=%s message_id=%s status=%s",
                external_message_id,
                existing.id,
                existing.status,
            )
            self._start_queue_worker(session_key=session_key)
            return existing
        
        message = self.runtime.enqueue_message(
            text=text,
            user_key=user_key,
            session_key=session_key,
            channel="whatsapp",
            external_message_id=external_message_id,
            sender_name=sender_name,
            metadata={"reply_to": reply_to},
        )

        self._start_queue_worker(session_key=session_key)
        return message

    def _find_existing_external_message(self, external_message_id: str) -> LangInboundMessage | None:
        if not external_message_id:
            return None
        return (
            LangInboundMessage.objects.filter(
                channel="whatsapp",
                external_message_id=external_message_id,
            )
            .order_by("created_at", "id")
            .first()
        )

    def resume_external_auth_session(self, *, auth_session_id: str, user_key: str, session_key: str) -> bool:
        from apps.lang.services import LangService

        result = LangService().resume_external_auth_session(
            auth_session_id=auth_session_id,
            user_key=user_key,
            session_key=session_key,
        )
        if not result:
            return False
        self._send_text(
            reply_to=session_key,
            text="Login do DocuSign concluido com sucesso. Vou retomar sua consulta.",
        )
        self._send_result(
            reply_to=session_key,
            result=result,
            user_key=user_key,
            query=result.get("text") or "",
        )
        return True

    def _start_queue_worker(self, *, session_key: str) -> None:
        worker = threading.Thread(
            target=self._process_pending_queue_in_thread,
            kwargs={"session_key": session_key},
            daemon=True,
            name=f"lang-whatsapp-queue-{session_key[:24]}",
        )
        worker.start()

    def _process_pending_queue_in_thread(self, *, session_key: str) -> None:
        close_old_connections()
        try:
            self.process_pending_queue(session_key=session_key)
        except Exception:
            logger.exception("[Lang WhatsApp] Erro inesperado no worker da fila.")
        finally:
            close_old_connections()

    def process_pending_queue(self, *, session_key: str) -> None:
        """Processa uma fila simples e sequencial para o grupo/sessao homologado."""
        with _QUEUE_LOCK:
            while True:
                self._recover_stale_processing_messages(session_key=session_key)
                if LangInboundMessage.objects.filter(
                    channel="whatsapp",
                    session_key=session_key,
                    status=LangInboundMessage.STATUS_PROCESSING,
                ).exists():
                    return

                message = (
                    LangInboundMessage.objects.filter(
                        channel="whatsapp",
                        session_key=session_key,
                        status=LangInboundMessage.STATUS_PENDING,
                    )
                    .order_by("created_at", "id")
                    .first()
                )
                if message is None:
                    return

                duplicate = self._find_duplicate_for_pending_message(message)
                if duplicate is not None:
                    message.status = LangInboundMessage.STATUS_IGNORED
                    message.error_message = f"Webhook duplicado de mensagem já registrada em #{duplicate.id}."
                    message.processed_at = timezone.now()
                    message.save(update_fields=["status", "error_message", "processed_at", "updated_at"])
                    logger.info(
                        "[Lang WhatsApp] Mensagem duplicada ignorada: message_id=%s duplicate_of=%s external_message_id=%s",
                        message.id,
                        duplicate.id,
                        message.external_message_id,
                    )
                    continue

                self.process_queued_message(message)
                message.refresh_from_db()
                if message.status == LangInboundMessage.STATUS_PENDING:
                    continue

    def _find_duplicate_for_pending_message(self, message: LangInboundMessage) -> LangInboundMessage | None:
        if not message.external_message_id:
            return None
        return (
            LangInboundMessage.objects.filter(
                channel=message.channel,
                external_message_id=message.external_message_id,
            )
            .exclude(id=message.id)
            .order_by("created_at", "id")
            .first()
        )

    def _recover_stale_processing_messages(self, *, session_key: str) -> int:
        stale_seconds = max(int(getattr(settings, "LANG_WHATSAPP_STALE_PROCESSING_SECONDS", 600) or 0), 60)
        threshold = timezone.now() - timedelta(seconds=stale_seconds)
        updated = LangInboundMessage.objects.filter(
            channel="whatsapp",
            session_key=session_key,
            status=LangInboundMessage.STATUS_PROCESSING,
            locked_at__lt=threshold,
        ).update(
            status=LangInboundMessage.STATUS_PENDING,
            error_message="Processamento anterior ficou travado e foi recolocado na fila.",
            updated_at=timezone.now(),
        )
        if updated:
            logger.warning("[Lang WhatsApp] %d mensagem(ns) travada(s) voltaram para a fila.", updated)
        return updated

    def process_queued_message(self, message: LangInboundMessage) -> LangInboundMessage:
        started_perf_counter = perf_counter()
        metadata = message.metadata_json or {}
        reply_to = metadata.get("reply_to") or message.session_key
        text = message.input_text
        user_key = message.user_key
        session_key = message.session_key
        run = self.runtime.start_run(message=message)

        route_step = self.runtime.start_step(
            run=run,
            step_name="langgraph_invoke",
            step_order=1,
            payload={"channel": "whatsapp", "reply_to": reply_to},
        )

        try:
            self._send_presence_if_enabled(reply_to=reply_to)
            if self._is_greeting_message(text):
                final_text = self._build_greeting_reply()
                result = {
                    "text": final_text,
                    "tool_calls": [],
                    "route_reason": "Saudacao simples recebida no canal WhatsApp.",
                    "router_raw_response": "",
                }
                self.runtime.finish_step(
                    step=route_step,
                    payload={
                        "route_reason": result["route_reason"],
                        "tool_name": "",
                    },
                )
                elapsed_seconds = result.get("elapsed_seconds") or (perf_counter() - started_perf_counter)
                result["elapsed_seconds"] = elapsed_seconds
                final_text = self._append_metrics_label(
                    final_text,
                    result,
                )
                result["text"] = final_text
                self.runtime.complete_run(
                    run=run,
                    route_name="chat",
                    tool_name="",
                    response_text=final_text,
                    metrics={
                        "tool_calls": 0,
                        "usage": result.get("usage") or {},
                        "elapsed_seconds": result.get("elapsed_seconds") or 0.0,
                    },
                    waiting_confirmation=False,
                )
                self._send_result(reply_to=reply_to, result=result, user_key=user_key, query=text)
                return message

            is_fast_path = self._is_capabilities_fast_path_message(text)

            from django.core.cache import cache
            cache_key = self.cache_policy.build_cache_key(text=text)
            cached_result = cache.get(cache_key) if self.cache_policy.should_read_cache(text=text) else None
            if cached_result:
                logger.info("[Lang WhatsApp] Cache hit para user=%s", user_key)
                result = cached_result
            else:
                self._send_intermediate_message_if_needed(text=text, reply_to=reply_to)
                use_memory_agent = self._should_run_memory_agent_sync(text=text, is_fast_path=is_fast_path)
                result = self.lang.ask_with_metadata(
                    text,
                    user_key=user_key,
                    session_key=session_key,
                    profile="normal",
                    use_model_router=getattr(settings, "LANG_WHATSAPP_USE_MODEL_ROUTER", True),
                    force_model_router=getattr(settings, "LANG_WHATSAPP_FORCE_MODEL_ROUTER", True),
                    use_memory_agent=use_memory_agent,
                    run_id=run.id,
                )

            tool_calls = result.get("tool_calls") or []
            first_tool_call = tool_calls[0] if tool_calls else {}
            tool_name = first_tool_call.get("tool") or first_tool_call.get("name") or ""
            final_text = result.get("text") or "Nao consegui gerar resposta."
            elapsed_seconds = result.get("elapsed_seconds") or (perf_counter() - started_perf_counter)
            result["elapsed_seconds"] = elapsed_seconds
            final_text = self._append_metrics_label(
                final_text,
                result,
            )
            result["text"] = final_text
            artifact = LangResponseArtifact.from_dict(result)
            if self.cache_policy.should_store_cache(
                text=text,
                tool_name=tool_name,
                needs_confirmation=artifact.needs_confirmation,
                has_media=bool(artifact.media_path),
                is_error=artifact.is_error,
            ):
                cache.set(cache_key, result, timeout=300)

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
                metrics={
                    "tool_calls": len(tool_calls),
                    "usage": result.get("usage") or {},
                    "elapsed_seconds": result.get("elapsed_seconds") or 0.0,
                },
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

            try:
                self._send_result(reply_to=reply_to, result=result, user_key=user_key, query=text, artifact=artifact)
            except Exception as send_exc:
                logger.exception("[Lang WhatsApp] Resposta gerada, mas falhou ao enviar para WhatsApp: %s", send_exc)
                self.runtime.record_background_note(
                    run=run,
                    step_name="whatsapp_delivery_failed",
                    payload={"error": str(send_exc), "reply_to": reply_to},
                )
                message.error_message = f"Resposta gerada, mas falhou ao enviar WhatsApp: {send_exc}"
                message.save(update_fields=["error_message", "updated_at"])
                return message
            self._schedule_postprocess_memory(
                text=text,
                user_key=user_key,
                session_key=session_key,
                result=result,
                run=run,
                was_sync_enabled=use_memory_agent if 'use_memory_agent' in locals() else False,
            )
            return message
        except Exception as exc:
            logger.exception("[Lang WhatsApp] Erro ao processar mensagem: %s", exc)
            self.runtime.finish_step(
                step=route_step,
                status="FAILED",
                payload={"error": str(exc)},
            )
            error_message = str(exc)
            if LangRetryPolicy.can_auto_retry(error_message=error_message, attempt_count=message.attempt_count):
                logger.info("[Lang WhatsApp] Reenfileirando mensagem (tentativa %d) após erro.", message.attempt_count)
                self.runtime.record_background_note(
                    run=run,
                    step_name="auto_retry_scheduled",
                    payload={
                        "attempt_count": message.attempt_count,
                        "error_kind": LangRetryPolicy.classify_error(error_message),
                    },
                )
                self.runtime.fail_run(run=run, error_message=error_message)
                message.status = LangInboundMessage.STATUS_PENDING
                message.error_message = f"Retry automatico pendente: {exc}"
                message.save(update_fields=["status", "error_message", "updated_at"])
                self._try_send_text(reply_to=reply_to, text="Ocorreu um erro ao processar. Vou tentar novamente em instantes...")
            else:
                self.runtime.fail_run(run=run, error_message=error_message)
                self._try_send_text(reply_to=reply_to, text=f"Erro ao processar mensagem após {message.attempt_count} tentativas: {exc}")
            return message

    def _send_result(
        self,
        *,
        reply_to: str,
        result: dict,
        user_key: str = "",
        query: str = "",
        artifact: LangResponseArtifact | None = None,
    ) -> None:
        artifact = artifact or LangResponseArtifact.from_dict(result)
        artifact.text = self._append_metrics_label(artifact.text, result)
        
        if artifact.needs_feedback and user_key:
            from django.core.cache import cache
            cache.set(f"lang:awaiting_feedback:{user_key}", {"query": query}, timeout=300)
            artifact.text += "\n\n*(Isso respondeu sua dúvida? Responda Sim ou Não)*"
        
        if artifact.media_path:
            path = Path(artifact.media_path)
            if path.exists() and path.is_file():
                if artifact.media_type == "image":
                    with path.open("rb") as file_handle:
                        self._send_image(reply_to=reply_to, image_bytes=file_handle.read(), caption=artifact.text)
                    return
                elif artifact.media_type == "document":
                    with path.open("rb") as file_handle:
                        self._send_file(
                            reply_to=reply_to,
                            file_bytes=file_handle.read(),
                            file_name=path.name,
                            caption=artifact.text,
                        )
                    return
                    
        self._send_text(reply_to=reply_to, text=artifact.text)

    def _send_text(self, *, reply_to: str, text: str, mentioned: list[str] | None = None) -> None:
        provider = self._get_provider()
        if provider is None:
            logger.error("[Lang WhatsApp] Nenhum provider Evolution API ativo encontrado.")
            return
        if mentioned:
            operation = lambda: provider.send_text(destination=reply_to, text=text, mentioned=mentioned)
        else:
            operation = lambda: provider.send_text(destination=reply_to, text=text)
        result = self._call_provider_with_retry(operation, label="texto")
        if not getattr(result, "success", False):
            raise RuntimeError(f"Falha ao enviar texto WhatsApp: {getattr(result, 'message', '')}")

    def _try_send_text(self, *, reply_to: str, text: str) -> None:
        try:
            self._send_text(reply_to=reply_to, text=text)
        except Exception:
            logger.exception("[Lang WhatsApp] Falha ao enviar mensagem de erro para o WhatsApp.")

    def _send_image(self, *, reply_to: str, image_bytes: bytes, caption: str = "") -> None:
        provider = self._get_provider()
        if provider is None:
            logger.error("[Lang WhatsApp] Nenhum provider Evolution API ativo encontrado.")
            return
        result = self._call_provider_with_retry(
            lambda: provider.send_image(destination=reply_to, image_bytes=image_bytes, caption=caption),
            label="imagem",
        )
        if not getattr(result, "success", False):
            raise RuntimeError(f"Falha ao enviar imagem WhatsApp: {getattr(result, 'message', '')}")

    def _send_file(self, *, reply_to: str, file_bytes: bytes, file_name: str, caption: str = "") -> None:
        provider = self._get_provider()
        if provider is None:
            logger.error("[Lang WhatsApp] Nenhum provider Evolution API ativo encontrado.")
            return
        result = self._call_provider_with_retry(
            lambda: provider.send_file(destination=reply_to, file_bytes=file_bytes, file_name=file_name, caption=caption),
            label="arquivo",
        )
        if not getattr(result, "success", False):
            raise RuntimeError(f"Falha ao enviar arquivo WhatsApp: {getattr(result, 'message', '')}")

    def _call_provider_with_retry(self, operation, *, label: str):
        attempts = max(int(getattr(settings, "LANG_WHATSAPP_SEND_ATTEMPTS", 2) or 1), 1)
        retry_delay = max(float(getattr(settings, "LANG_WHATSAPP_SEND_RETRY_DELAY_SECONDS", 1.0) or 0), 0.0)
        result = None
        for attempt in range(1, attempts + 1):
            result = operation()
            if getattr(result, "success", False):
                return result
            message = getattr(result, "message", "")
            if attempt < attempts and self._is_transient_send_error(message):
                logger.warning(
                    "[Lang WhatsApp] Falha temporaria ao enviar %s (tentativa %d/%d): %s",
                    label,
                    attempt,
                    attempts,
                    message,
                )
                if retry_delay:
                    sleep(retry_delay)
                continue
            return result
        return result

    def _is_transient_send_error(self, message: str) -> bool:
        lowered = (message or "").lower()
        return any(term in lowered for term in ("timeout", "conexao", "conexão", "connection", "tempor"))

    def _get_provider(self):
        config = self.notifications.get_default_enabled_provider()
        if config is None:
            return None
        return self.notifications.get_provider(config)

    def _build_metrics_label(self, result: dict) -> str:
        return self._build_metrics_label_from_values(
            elapsed=result.get("elapsed_seconds") or 0,
            usage=result.get("usage") or {},
            include_zero_tokens=False,
        )

    def _append_metrics_label(self, text: str, result: dict, *, elapsed_fallback: float = 0.0) -> str:
        usage = result.get("usage") or {}
        elapsed = result.get("elapsed_seconds") or elapsed_fallback or 0
        label = self._build_metrics_label_from_values(
            elapsed=elapsed,
            usage=usage,
            include_zero_tokens=bool(elapsed),
        )
        if not label or label in text:
            return text
        return f"{text}\n\n{label}" if text else label

    def _build_metrics_label_from_values(
        self,
        *,
        elapsed: float,
        usage: dict,
        include_zero_tokens: bool = False,
    ) -> str:
        tokens = (
            usage.get("completion_tokens")
            or usage.get("total_tokens")
            or usage.get("eval_count")
            or 0
        )
        if not elapsed and not tokens:
            return ""
        if not tokens and not include_zero_tokens:
            return ""

        parts = []
        if elapsed:
            parts.append(f"⏱ {float(elapsed):.1f}s")
        if tokens or include_zero_tokens:
            parts.append(f"⚡ {int(tokens)} tokens")
        if elapsed and (tokens or include_zero_tokens):
            parts.append(f"🚀 {int(tokens) / float(elapsed):.1f} t/s")
        return " ".join(parts)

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

    def _is_greeting_message(self, text: str) -> bool:
        normalized = " ".join((text or "").strip().lower().split())
        return normalized in {"oi", "ola", "olá", "bom dia", "boa tarde", "boa noite"}

    def _is_capabilities_fast_path_message(self, text: str) -> bool:
        normalized = " ".join((text or "").strip().lower().split())
        if normalized in {"menu", "ajuda", "help"}:
            return True
        capability_phrases = (
            "o que voce faz",
            "o que você faz",
            "o que posso fazer",
            "o que eu posso fazer",
            "quais sao minhas opcoes",
            "quais são minhas opções",
            "quais sao suas opcoes",
            "quais são suas opções",
            "quais as capacidades",
            "quais suas capacidades",
        )
        return any(phrase in normalized for phrase in capability_phrases)

    def _send_intermediate_message_if_needed(self, *, text: str, reply_to: str) -> None:
        import unicodedata
        ascii_text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
        normalized = " ".join(ascii_text.lower().split())
        
        if "dashboard" in normalized or "relatorio" in normalized:
            from datetime import date
            today = date.today()
            mes_alvo = today.month
            if "passado" in normalized or "anterior" in normalized:
                mes_alvo = today.month - 1
                if mes_alvo == 0:
                    mes_alvo = 12
            nomes_meses = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
            nome_mes = nomes_meses[mes_alvo]
            self._send_text(reply_to=reply_to, text=f"⏳ Gerando dashboard do mês de {nome_mes}, só um instante...")
        elif "sincronizar" in normalized or "atualiza" in normalized or "sync" in normalized:
            self._send_text(reply_to=reply_to, text="🔄 Iniciando sincronização, aguarde...")

    def _build_greeting_reply(self) -> str:
        hour = timezone.localtime().hour
        if hour < 12:
            salute = "Bom dia"
        elif hour < 18:
            salute = "Boa tarde"
        else:
            salute = "Boa noite"
        return f"Olá! {salute}. Em que posso te ajudar?"

    def _should_run_memory_agent_sync(self, *, text: str, is_fast_path: bool) -> bool:
        if is_fast_path:
            return False
        if not getattr(settings, "LANG_WHATSAPP_USE_MEMORY_AGENT", False):
            return False
        normalized = " ".join((text or "").strip().lower().split())
        if normalized in {
            "quem sai de ferias hoje",
            "quem volta hoje",
            "ultima sincronizacao",
            "última sincronização",
            "previsao hoje",
            "previsão hoje",
        }:
            return False
        return True

    def _schedule_postprocess_memory(
        self,
        *,
        text: str,
        user_key: str,
        session_key: str,
        result: dict,
        run,
        was_sync_enabled: bool,
    ) -> None:
        if was_sync_enabled:
            return
        final_answer = str(result.get("text") or "").strip()
        if not final_answer:
            return
        tool_calls = result.get("tool_calls") or []
        route = "tool" if tool_calls else "chat"
        task_ref = enqueue_memory_postprocess(
            user_key=user_key,
            session_key=session_key,
            user_input=text,
            final_answer=final_answer,
            route=route,
            tool_calls=tool_calls,
            model=result.get("model"),
        )
        self.runtime.record_background_note(
            run=run,
            step_name="memory_postprocess_enqueued",
            payload={"task_ref": task_ref, "route": route},
        )
