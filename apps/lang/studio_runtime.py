from __future__ import annotations

from time import perf_counter
from typing import Any

from django.utils import timezone

from apps.lang.models import (
    LangExecutionRun,
    LangExecutionStep,
    LangInboundMessage,
    LangToolAudit,
)


class LangStudioRuntimeService:
    """Serviços mínimos para a futura fila/execução operacional do Studio."""

    def enqueue_message(
        self,
        *,
        text: str,
        user_key: str,
        session_key: str = "",
        channel: str = "lang",
        external_message_id: str = "",
        sender_name: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> LangInboundMessage:
        return LangInboundMessage.objects.create(
            channel=channel,
            external_message_id=external_message_id,
            user_key=user_key,
            session_key=session_key,
            sender_name=sender_name,
            input_text=text,
            metadata_json=metadata or {},
        )

    def start_run(
        self,
        *,
        message: LangInboundMessage,
        model_name: str = "",
    ) -> LangExecutionRun:
        message.status = LangInboundMessage.STATUS_PROCESSING
        message.attempt_count += 1
        message.locked_at = timezone.now()
        message.save(update_fields=["status", "attempt_count", "locked_at", "updated_at"])
        return LangExecutionRun.objects.create(
            inbound_message=message,
            user_key=message.user_key,
            session_key=message.session_key,
            model_name=model_name,
            input_text=message.input_text,
        )

    def start_step(
        self,
        *,
        run: LangExecutionRun,
        step_name: str,
        step_order: int,
        payload: dict[str, Any] | None = None,
    ) -> LangExecutionStep:
        step = LangExecutionStep.objects.create(
            execution_run=run,
            step_name=step_name,
            step_order=step_order,
            payload_json=payload or {},
        )
        step._started_perf_counter = perf_counter()
        return step

    def finish_step(
        self,
        *,
        step: LangExecutionStep,
        status: str = LangExecutionStep.STATUS_COMPLETED,
        payload: dict[str, Any] | None = None,
    ) -> LangExecutionStep:
        duration_ms = self._duration_ms(getattr(step, "_started_perf_counter", None))
        step.status = status
        step.finished_at = timezone.now()
        step.duration_ms = duration_ms
        if payload is not None:
            step.payload_json = payload
        step.save(update_fields=["status", "finished_at", "duration_ms", "payload_json"])
        return step

    def complete_run(
        self,
        *,
        run: LangExecutionRun,
        route_name: str = "",
        tool_name: str = "",
        response_text: str = "",
        metrics: dict[str, Any] | None = None,
        waiting_confirmation: bool = False,
    ) -> LangExecutionRun:
        finished_at = timezone.now()
        duration_ms = int((finished_at - run.started_at).total_seconds() * 1000)
        run.route_name = route_name
        run.tool_name = tool_name
        run.response_text = response_text
        run.metrics_json = metrics or {}
        run.finished_at = finished_at
        run.duration_ms = max(duration_ms, 0)
        run.status = (
            LangExecutionRun.STATUS_WAITING_CONFIRMATION
            if waiting_confirmation
            else LangExecutionRun.STATUS_COMPLETED
        )
        run.save(
            update_fields=[
                "route_name",
                "tool_name",
                "response_text",
                "metrics_json",
                "finished_at",
                "duration_ms",
                "status",
            ]
        )
        if run.inbound_message_id:
            run.inbound_message.status = (
                LangInboundMessage.STATUS_WAITING_CONFIRMATION
                if waiting_confirmation
                else LangInboundMessage.STATUS_DONE
            )
            run.inbound_message.response_text = response_text
            run.inbound_message.processed_at = finished_at
            run.inbound_message.save(
                update_fields=["status", "response_text", "processed_at", "updated_at"]
            )
        return run

    def fail_run(
        self,
        *,
        run: LangExecutionRun,
        error_message: str,
        route_name: str = "",
        tool_name: str = "",
    ) -> LangExecutionRun:
        finished_at = timezone.now()
        duration_ms = int((finished_at - run.started_at).total_seconds() * 1000)
        run.route_name = route_name
        run.tool_name = tool_name
        run.status = LangExecutionRun.STATUS_FAILED
        run.error_message = error_message
        run.finished_at = finished_at
        run.duration_ms = max(duration_ms, 0)
        run.save(
            update_fields=[
                "route_name",
                "tool_name",
                "status",
                "error_message",
                "finished_at",
                "duration_ms",
            ]
        )
        if run.inbound_message_id:
            run.inbound_message.status = LangInboundMessage.STATUS_FAILED
            run.inbound_message.error_message = error_message
            run.inbound_message.processed_at = finished_at
            run.inbound_message.save(
                update_fields=["status", "error_message", "processed_at", "updated_at"]
            )
        return run

    def record_tool_audit(
        self,
        *,
        user_key: str,
        session_key: str,
        tool_name: str,
        input_text: str = "",
        action_name: str = "",
        requires_confirmation: bool = False,
        confirmed: bool = False,
        arguments: dict[str, Any] | None = None,
        result: dict[str, Any] | None = None,
        message: LangInboundMessage | None = None,
        run: LangExecutionRun | None = None,
    ) -> LangToolAudit:
        return LangToolAudit.objects.create(
            inbound_message=message,
            execution_run=run,
            user_key=user_key,
            session_key=session_key,
            tool_name=tool_name,
            action_name=action_name,
            requires_confirmation=requires_confirmation,
            confirmed=confirmed,
            input_text=input_text,
            arguments_json=arguments or {},
            result_json=result or {},
        )

    def record_background_note(
        self,
        *,
        run: LangExecutionRun,
        step_name: str,
        payload: dict[str, Any] | None = None,
    ) -> LangExecutionStep:
        return LangExecutionStep.objects.create(
            execution_run=run,
            step_name=step_name,
            step_order=99,
            status=LangExecutionStep.STATUS_COMPLETED,
            payload_json=payload or {},
            finished_at=timezone.now(),
            duration_ms=0,
        )

    def _duration_ms(self, started_perf_counter: float | None) -> int:
        if started_perf_counter is None:
            return 0
        return max(int((perf_counter() - started_perf_counter) * 1000), 0)

    def check_cancellation(self, run_id: int) -> None:
        run = LangExecutionRun.objects.filter(id=run_id).select_related("inbound_message").first()
        if run and run.inbound_message and run.inbound_message.status == LangInboundMessage.STATUS_CANCELLED:
            raise Exception("Execucao cancelada pelo usuario.")
