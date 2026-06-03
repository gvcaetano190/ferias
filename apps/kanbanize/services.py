from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.core.models import OperationalSettings
from apps.kanbanize.client import KanbanizeAPI
from apps.kanbanize.models import (
    KanbanizeAlertAudit,
    KanbanizeAlertState,
    KanbanizeColumnCache,
    KanbanizeLaneCache,
    KanbanizeWorkflowCache,
)


class KanbanizeBoardStructureService:
    def sync_board_structure(self, board_id: int, structure: dict[str, Any]) -> dict[str, int]:
        workflows = structure.get("workflows", []) or []
        columns = structure.get("colunas", []) or []
        lanes = structure.get("lanes", []) or []

        with transaction.atomic():
            workflow_ids = self._sync_items(
                model=KanbanizeWorkflowCache,
                board_id=board_id,
                items=workflows,
                id_field="workflow_id",
            )
            column_ids = self._sync_items(
                model=KanbanizeColumnCache,
                board_id=board_id,
                items=columns,
                id_field="column_id",
            )
            lane_ids = self._sync_items(
                model=KanbanizeLaneCache,
                board_id=board_id,
                items=lanes,
                id_field="lane_id",
            )

        return {
            "workflows": len(workflow_ids),
            "colunas": len(column_ids),
            "lanes": len(lane_ids),
        }

    def resolve_ids(
        self,
        board_id: int,
        workflow_name: str | None = None,
        column_name: str | None = None,
        lane_name: str | None = None,
    ) -> dict[str, int | None]:
        workflow_id = None
        column_id = None
        lane_id = None

        if workflow_name:
            workflow = KanbanizeWorkflowCache.objects.filter(
                board_id=board_id,
                name__iexact=workflow_name.strip(),
            ).order_by("workflow_id").first()
            if workflow:
                workflow_id = workflow.workflow_id

        if column_name:
            column_query = KanbanizeColumnCache.objects.filter(
                board_id=board_id,
                name__iexact=column_name.strip(),
            )
            if workflow_id:
                column_query = column_query.filter(workflow_id=workflow_id)
            column = column_query.order_by("column_id").first()
            if column:
                column_id = column.column_id

        if lane_name:
            lane_query = KanbanizeLaneCache.objects.filter(
                board_id=board_id,
                name__iexact=lane_name.strip(),
            )
            if workflow_id:
                lane_query = lane_query.filter(workflow_id=workflow_id)
            lane = lane_query.order_by("lane_id").first()
            if lane:
                lane_id = lane.lane_id

        return {
            "workflow_id": workflow_id,
            "column_id": column_id,
            "lane_id": lane_id,
        }

    def _sync_items(
        self,
        *,
        model,
        board_id: int,
        items: list[dict[str, Any]],
        id_field: str,
    ) -> list[int]:
        seen_ids: list[int] = []

        for item in items:
            external_id = item.get(id_field)
            if not external_id:
                continue
            seen_ids.append(int(external_id))
            obj, _ = model.objects.get_or_create(
                board_id=board_id,
                **{id_field: external_id},
            )
            if hasattr(obj, "workflow_id"):
                obj.workflow_id = item.get("workflow_id")
            obj.name = (item.get("name") or "").strip() or str(external_id)
            obj.raw_payload = item
            obj.save()

        model.objects.filter(board_id=board_id).exclude(
            **{f"{id_field}__in": seen_ids or [-1]}
        ).delete()

        return seen_ids


class KanbanizeDeliveryBoardService:
    WORKFLOW_NAME = "Entrega  / Envio"
    MONITOR_WORKFLOW_NAME = "Monitor / Entrega  / Envio"
    COLUMN_NAMES = (
        "Na Logistica",
        "Aguardando Retirar (Presencial)",
        "Recebido pelo Colaborador",
    )

    def list_cards(
        self,
        *,
        api: KanbanizeAPI,
        board_id: int,
        workflow_name: str | None = None,
        column_names: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        workflow_name = workflow_name or self.WORKFLOW_NAME
        selected_columns = list(column_names or self.COLUMN_NAMES)

        structure_service = KanbanizeBoardStructureService()
        workflow = structure_service.resolve_ids(
            board_id=board_id,
            workflow_name=workflow_name,
        )
        workflow_id = workflow.get("workflow_id")
        if not workflow_id:
            return {
                "success": False,
                "message": f"Nao encontrei o workflow '{workflow_name}' no cache do Kanbanize.",
            }

        resolved_columns: list[dict[str, Any]] = []
        missing_columns: list[str] = []
        for column_name in selected_columns:
            resolved = structure_service.resolve_ids(
                board_id=board_id,
                workflow_name=workflow_name,
                column_name=column_name,
            )
            if not resolved.get("column_id"):
                missing_columns.append(column_name)
                continue
            resolved_columns.append(
                {
                    "name": column_name,
                    "column_id": int(resolved["column_id"]),
                }
            )

        if missing_columns:
            missing = ", ".join(missing_columns)
            return {
                "success": False,
                "message": f"Nao encontrei as colunas {missing} no workflow '{workflow_name}'.",
            }

        column_ids = [item["column_id"] for item in resolved_columns]
        cards_result = api.buscar_cards_completos_paralelo(
            board_ids=[board_id],
            workflow_ids=[int(workflow_id)],
            column_ids=column_ids,
            per_page=200,
            sem_detalhes=False,
        )
        if not cards_result.get("sucesso"):
            return {
                "success": False,
                "message": f"Erro na API Kanbanize: {cards_result.get('mensagem')}",
            }

        grouped_cards: dict[int, list[dict[str, Any]]] = {column_id: [] for column_id in column_ids}
        for card in cards_result.get("dados") or []:
            column_id = int(card.get("column_id") or 0)
            if column_id in grouped_cards:
                grouped_cards[column_id].append(card)

        return {
            "success": True,
            "workflow_name": workflow_name,
            "workflow_id": int(workflow_id),
            "columns": [
                {
                    "name": item["name"],
                    "column_id": item["column_id"],
                    "cards": grouped_cards.get(item["column_id"], []),
                }
                for item in resolved_columns
            ],
        }


@dataclass
class KanbanizeCommandResult:
    success: bool
    message: str
    mentioned: list[str] | None = None


class KanbanizeArrivalCommandService:
    WORKFLOW_NAME = "Desligamento"
    SOURCE_COLUMN_NAME = "Aguardando Ativo"
    TARGET_COLUMN_NAME = "Done"

    def execute(self, raw_term: str) -> KanbanizeCommandResult:
        term = (raw_term or "").strip()
        if not term:
            return KanbanizeCommandResult(
                success=False,
                message="Erro: informe o codigo ou nome do card depois de 'chegou'.",
            )

        settings = OperationalSettings.get_solo()
        if not settings.kanbanize_base_url or not settings.kanbanize_api_key:
            return KanbanizeCommandResult(
                success=False,
                message="Erro: Kanbanize nao configurado no Admin.",
            )
        if not settings.kanbanize_board_id:
            return KanbanizeCommandResult(
                success=False,
                message="Erro: board do Kanbanize nao configurado no Admin.",
            )

        board_id = settings.kanbanize_board_id
        api = KanbanizeAPI(settings.kanbanize_base_url, settings.kanbanize_api_key)
        resolved_flow = self._resolve_flow(api=api, board_id=board_id)
        if "error_message" in resolved_flow:
            return KanbanizeCommandResult(
                success=False,
                message=str(resolved_flow["error_message"]),
            )

        workflow_id = resolved_flow["workflow_id"]
        source_column_id = resolved_flow["source_column_id"]
        target_column_id = resolved_flow["target_column_id"]
        if not workflow_id or not source_column_id or not target_column_id:
            return KanbanizeCommandResult(
                success=False,
                message=(
                    "Erro: nao consegui resolver o fluxo Desligamento ou as colunas "
                    "Aguardando Ativo / Done no cache do board."
                ),
            )
        workflow_id = int(workflow_id)
        source_column_id = int(source_column_id)
        target_column_id = int(target_column_id)

        source_cards_result = self._listar_cards_coluna(
            api=api,
            board_id=board_id,
            workflow_id=workflow_id,
            column_id=source_column_id,
        )
        if not source_cards_result.get("sucesso"):
            return KanbanizeCommandResult(
                success=False,
                message=f"Erro ao consultar cards no Kanbanize: {source_cards_result.get('mensagem')}",
            )

        matches = self._filtrar_cards(source_cards_result.get("dados", []), term)
        if len(matches) > 1:
            lines = [
                f"Erro: encontrei mais de 1 card para '{term}' em Desligamento > Aguardando Ativo.",
                "",
                "Opcoes:",
            ]
            for card in matches[:10]:
                lines.append(f"[{card.get('card_id')}] {card.get('title')}")
            lines.append("")
            lines.append("Seja mais especifico ou envie o ID do card.")
            return KanbanizeCommandResult(success=False, message="\n".join(lines))

        if not matches:
            done_cards_result = self._listar_cards_coluna(
                api=api,
                board_id=board_id,
                workflow_id=workflow_id,
                column_id=target_column_id,
            )
            if done_cards_result.get("sucesso"):
                done_matches = self._filtrar_cards(done_cards_result.get("dados", []), term)
                if done_matches:
                    card = done_matches[0]
                    return KanbanizeCommandResult(
                        success=True,
                        message=self._build_already_done_message(card),
                    )

            return KanbanizeCommandResult(
                success=False,
                message=(
                    f"Erro: nao encontrei card para '{term}' em "
                    "Desligamento > Aguardando Ativo."
                ),
            )

        card = matches[0]
        move_result = api.mover_card(
            card_id=card.get("card_id"),
            board_id=board_id,
            workflow_id=workflow_id,
            column_id=target_column_id,
        )
        if not move_result.get("sucesso"):
            return KanbanizeCommandResult(
                success=False,
                message=f"Erro ao mover card no Kanbanize: {move_result.get('mensagem')}",
            )

        return KanbanizeCommandResult(
            success=True,
            message=self._build_success_message(card, settings.kanbanize_checklist_contact),
            mentioned=self._build_mentions(settings.kanbanize_checklist_contact),
        )

    def _listar_cards_coluna(
        self,
        *,
        api: KanbanizeAPI,
        board_id: int,
        workflow_id: int,
        column_id: int,
        fields: str = "card_id,title,board_id,workflow_id,column_id",
    ) -> dict[str, Any]:
        all_cards: list[dict[str, Any]] = []
        page = 1

        while True:
            result = api.buscar_cards_simples(
                board_ids=[board_id],
                workflow_ids=[workflow_id],
                column_ids=[column_id],
                page=page,
                per_page=200,
                fields=fields,
            )
            if not result.get("sucesso"):
                return result

            cards = result.get("dados", []) or []
            all_cards.extend(cards)

            pagination = result.get("paginacao") or {}
            all_pages = int(pagination.get("all_pages") or 1)
            current_page = int(pagination.get("current_page") or page)
            if current_page >= all_pages:
                break
            page += 1

        return {"sucesso": True, "dados": all_cards, "status_code": 200}

    def _filtrar_cards(self, cards: list[dict[str, Any]], term: str) -> list[dict[str, Any]]:
        term_normalized = self._normalize(term)
        if term_normalized.isdigit():
            exact = [card for card in cards if str(card.get("card_id")) == term_normalized]
            if exact:
                return exact

        return [
            card
            for card in cards
            if term_normalized in self._normalize(str(card.get("title") or ""))
            or term_normalized == self._normalize(str(card.get("card_id") or ""))
        ]

    def _normalize(self, value: str) -> str:
        text = unicodedata.normalize("NFKD", value or "")
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
        return text.lower().strip()

    def _build_success_message(self, card: dict[str, Any], checklist_contact: str) -> str:
        card_title = (card.get("title") or "").strip() or f"card {card.get('card_id')}"
        mention_token = self._mention_token(checklist_contact)
        if mention_token:
            return (
                f"Máquina {card_title} movida para Done.\n"
                f"{mention_token} favor fazer o checklist de devolução."
            )
        return f"Máquina {card_title} movida para Done."

    def _build_already_done_message(self, card: dict[str, Any]) -> str:
        card_title = (card.get("title") or "").strip() or f"card {card.get('card_id')}"
        return f"A máquina {card_title} já está em Done."

    def _mention_token(self, raw_contact: str) -> str:
        digits = "".join(char for char in (raw_contact or "") if char.isdigit())
        if not digits:
            return ""
        if not digits.startswith("55") and len(digits) >= 10:
            digits = f"55{digits}"
        return f"@{digits}"

    def _build_mentions(self, raw_contact: str) -> list[str] | None:
        return [raw_contact] if (raw_contact or "").strip() else None

    def _resolve_flow(self, *, api: KanbanizeAPI, board_id: int) -> dict[str, Any]:
        structure_service = KanbanizeBoardStructureService()

        resolved = structure_service.resolve_ids(
            board_id=board_id,
            workflow_name=self.WORKFLOW_NAME,
            column_name=self.SOURCE_COLUMN_NAME,
        )
        target_resolved = structure_service.resolve_ids(
            board_id=board_id,
            workflow_name=self.WORKFLOW_NAME,
            column_name=self.TARGET_COLUMN_NAME,
        )

        if (
            not resolved["workflow_id"]
            or not resolved["column_id"]
            or not target_resolved["column_id"]
        ):
            sync_result = api.descobrir_estrutura_board(board_id)
            if not sync_result.get("sucesso"):
                return {
                    "error_message": (
                        f"Erro ao sincronizar estrutura do Kanbanize: {sync_result.get('mensagem')}"
                    )
                }
            structure_service.sync_board_structure(board_id, sync_result.get("dados", {}))
            resolved = structure_service.resolve_ids(
                board_id=board_id,
                workflow_name=self.WORKFLOW_NAME,
                column_name=self.SOURCE_COLUMN_NAME,
            )
            target_resolved = structure_service.resolve_ids(
                board_id=board_id,
                workflow_name=self.WORKFLOW_NAME,
                column_name=self.TARGET_COLUMN_NAME,
            )

        return {
            "workflow_id": resolved.get("workflow_id"),
            "source_column_id": resolved.get("column_id"),
            "target_column_id": target_resolved.get("column_id"),
        }


class KanbanizeOverdueReturnAlertService:
    WORKFLOW_NAME = "Desligamento"
    COLUMN_NAME = "Aguardando Ativo"
    ALERT_THRESHOLD_DAYS = 5
    ALLOWED_WEEKDAYS = {1, 4}  # terça e sexta

    def run(self, *, notify: bool = True) -> dict[str, Any]:
        settings = OperationalSettings.get_solo()
        if not settings.kanbanize_base_url or not settings.kanbanize_api_key:
            return {"status": "skipped", "message": "Kanbanize não configurado no Admin.", "alerts_sent": 0}
        if not settings.kanbanize_board_id:
            return {"status": "skipped", "message": "Board do Kanbanize não configurado no Admin.", "alerts_sent": 0}

        board_id = settings.kanbanize_board_id
        api = KanbanizeAPI(settings.kanbanize_base_url, settings.kanbanize_api_key)
        resolved_flow = KanbanizeArrivalCommandService()._resolve_flow(api=api, board_id=board_id)
        workflow_id = resolved_flow.get("workflow_id")
        source_column_id = resolved_flow.get("source_column_id")
        if not workflow_id or not source_column_id:
            return {
                "status": "error",
                "message": "Não foi possível resolver Desligamento > Aguardando Ativo no cache do board.",
                "alerts_sent": 0,
            }

        cards_result = KanbanizeArrivalCommandService()._listar_cards_coluna(
            api=api,
            board_id=int(board_id),
            workflow_id=int(workflow_id),
            column_id=int(source_column_id),
            fields="card_id,title,board_id,workflow_id,column_id,created_at,in_current_position_since",
        )
        if not cards_result.get("sucesso"):
            return {
                "status": "error",
                "message": f"Erro ao consultar cards no Kanbanize: {cards_result.get('mensagem')}",
                "alerts_sent": 0,
            }

        alerts_sent = 0
        overdue_cards = 0
        skipped_duplicates = 0
        skipped_schedule = 0
        details: list[str] = []
        now = timezone.now()

        for card in cards_result.get("dados", []) or []:
            card_detail: dict[str, Any] = {}
            created_at = self._parse_position_since(card.get("created_at"))
            if not created_at:
                detail_result = api.buscar_detalhe_unico(card.get("card_id"))
                if not detail_result.get("sucesso"):
                    details.append(f"Falha ao buscar detalhes do card {card.get('card_id')}.")
                    continue
                card_detail = detail_result.get("dados", {}) or {}
                created_at = self._parse_position_since(card_detail.get("created_at"))

            if not created_at:
                details.append(f"Card {card.get('card_id')} ignorado: sem data de criacao.")
                continue

            days_in_column = max((timezone.now() - created_at).days, 0)
            if days_in_column < self.ALERT_THRESHOLD_DAYS:
                continue

            overdue_cards += 1
            if not card_detail:
                detail_result = api.buscar_detalhe_unico(card.get("card_id"))
                if not detail_result.get("sucesso"):
                    details.append(f"Falha ao buscar detalhes do card {card.get('card_id')}.")
                    continue
                card_detail = detail_result.get("dados", {}) or {}
            person_name = self._extract_person_name(card_detail, settings.kanbanize_person_name_field_id)
            state = self._get_or_update_state(
                board_id=int(board_id),
                workflow_id=int(workflow_id),
                column_id=int(source_column_id),
                card=card,
                started_at=created_at,
                days_in_column=days_in_column,
                person_name=person_name,
            )
            if state.snoozed_until and state.snoozed_until > now:
                skipped_schedule += 1
                details.append(
                    f"Card {card.get('card_id')} adiado até {timezone.localtime(state.snoozed_until).strftime('%d/%m/%Y')}."
                )
                continue
            if not self._is_allowed_notification_day(now):
                state.next_notification_at = self._next_allowed_notification(now)
                state.save(update_fields=["next_notification_at", "updated_at"])
                skipped_schedule += 1
                details.append(
                    f"Card {card.get('card_id')} fora da janela de cobrança. Próxima em "
                    f"{timezone.localtime(state.next_notification_at).strftime('%d/%m/%Y %H:%M')}."
                )
                continue
            if state.next_notification_at and state.next_notification_at > now:
                skipped_schedule += 1
                details.append(
                    f"Card {card.get('card_id')} aguardando próxima cobrança em "
                    f"{timezone.localtime(state.next_notification_at).strftime('%d/%m/%Y %H:%M')}."
                )
                continue

            message = self._build_alert_message(
                machine_name=(card.get("title") or "").strip() or str(card.get("card_id")),
                person_name=person_name,
                days_in_column=days_in_column,
                overdue_contact=settings.kanbanize_overdue_contact or settings.kanbanize_checklist_contact,
            )

            if notify:
                from apps.lang.whatsapp_service import LangWhatsappService
                from django.conf import settings as django_settings

                allowed_group = getattr(django_settings, "BOT_ALLOWED_GROUP", "")
                if not allowed_group:
                    return {
                        "status": "skipped",
                        "message": "BOT_ALLOWED_GROUP não está configurado.",
                        "alerts_sent": alerts_sent,
                    }
                LangWhatsappService()._send_text(
                    reply_to=allowed_group,
                    text=message,
                    mentioned=self._build_mentions(
                        settings.kanbanize_overdue_contact or settings.kanbanize_checklist_contact
                    ),
                )
                state.last_notified_at = now
                state.next_notification_at = self._next_allowed_notification(now)
                state.snoozed_until = None
                state.days_in_column = days_in_column
                state.payload = {
                    **(state.payload or {}),
                    "person_name": person_name,
                    "message": message,
                    "date_basis": "created_at",
                }
                state.save(
                    update_fields=[
                        "last_notified_at",
                        "next_notification_at",
                        "snoozed_until",
                        "days_in_column",
                        "payload",
                        "updated_at",
                    ]
                )
                KanbanizeAlertAudit.objects.create(
                    alert_type=KanbanizeAlertAudit.ALERT_OVERDUE_RETURN,
                    board_id=int(board_id),
                    card_id=int(card.get("card_id")),
                    workflow_id=int(workflow_id),
                    column_id=int(source_column_id),
                    card_title=(card.get("title") or "").strip(),
                    current_position_since=created_at,
                    days_in_column=days_in_column,
                    payload={
                        "person_name": person_name,
                        "message": message,
                        "date_basis": "created_at",
                    },
                )
                alerts_sent += 1
                details.append(f"Card {card.get('card_id')} alertado com {days_in_column} dias.")
            else:
                state.days_in_column = days_in_column
                state.payload = {
                    **(state.payload or {}),
                    "person_name": person_name,
                    "message_preview": message,
                    "date_basis": "created_at",
                }
                state.save(update_fields=["days_in_column", "payload", "updated_at"])
                details.append(f"Card {card.get('card_id')} entraria em alerta com {days_in_column} dias.")

        return {
            "status": "success",
            "message": "Verificação de devolução pendente concluída.",
            "alerts_sent": alerts_sent,
            "overdue_cards": overdue_cards,
            "skipped_duplicates": skipped_duplicates,
            "skipped_schedule": skipped_schedule,
            "details": details,
        }

    def _parse_position_since(self, value: Any):
        if not value:
            return None
        if isinstance(value, datetime):
            return value if timezone.is_aware(value) else timezone.make_aware(value, timezone.get_current_timezone())
        text = str(value).strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed, timezone.get_current_timezone())

    def _extract_person_name(self, card_detail: dict[str, Any], field_id: int | None) -> str:
        custom_fields = card_detail.get("custom_fields", []) or []
        if field_id:
            for item in custom_fields:
                if int(item.get("field_id") or 0) != int(field_id):
                    continue
                value = (item.get("display_value") or item.get("value") or "").strip()
                if value:
                    return value

        for item in custom_fields:
            value = (item.get("display_value") or item.get("value") or "").strip()
            if value and len(value.split()) >= 2 and not any(char.isdigit() for char in value):
                return value

        return "Não identificado"

    def _build_alert_message(
        self,
        *,
        machine_name: str,
        person_name: str,
        days_in_column: int,
        overdue_contact: str,
    ) -> str:
        mention_token = self._mention_token(overdue_contact)
        lines = [
            "Alerta de devolução pendente",
            "",
            f"Máquina: {machine_name}",
            f"Pessoa: {person_name}",
            f"Tempo desde a criação do card: {days_in_column} dias",
            "",
        ]
        if mention_token:
            lines.append(f"{mention_token} Por favor, cobrar o RH sobre este caso.")
        else:
            lines.append("Por favor, cobrar o RH sobre este caso.")
        return "\n".join(lines)

    def _mention_token(self, raw_contact: str) -> str:
        digits = "".join(char for char in (raw_contact or "") if char.isdigit())
        if not digits:
            return ""
        if not digits.startswith("55") and len(digits) >= 10:
            digits = f"55{digits}"
        return f"@{digits}"

    def _build_mentions(self, raw_contact: str) -> list[str] | None:
        return [raw_contact] if (raw_contact or "").strip() else None

    def _is_allowed_notification_day(self, value) -> bool:
        local_value = timezone.localtime(value)
        return local_value.weekday() in self.ALLOWED_WEEKDAYS

    def _next_allowed_notification(self, value):
        local_value = timezone.localtime(value)
        candidate = local_value
        if self._is_allowed_notification_day(local_value):
            candidate = local_value + timedelta(days=1)
        while candidate.weekday() not in self.ALLOWED_WEEKDAYS:
            candidate += timedelta(days=1)
        return candidate.replace(hour=9, minute=0, second=0, microsecond=0)

    def _get_or_update_state(
        self,
        *,
        board_id: int,
        workflow_id: int,
        column_id: int,
        card: dict[str, Any],
        started_at,
        days_in_column: int,
        person_name: str,
    ) -> KanbanizeAlertState:
        state, created = KanbanizeAlertState.objects.get_or_create(
            alert_type=KanbanizeAlertAudit.ALERT_OVERDUE_RETURN,
            card_id=int(card.get("card_id")),
            defaults={
                "board_id": board_id,
                "workflow_id": workflow_id,
                "column_id": column_id,
                "card_title": (card.get("title") or "").strip(),
                "current_position_since": started_at,
                "days_in_column": days_in_column,
                "payload": {"person_name": person_name, "date_basis": "created_at"},
            },
        )
        if created:
            return state

        state.board_id = board_id
        state.workflow_id = workflow_id
        state.column_id = column_id
        state.card_title = (card.get("title") or "").strip()
        state.days_in_column = days_in_column
        current_payload = state.payload or {}
        if state.current_position_since != started_at:
            state.current_position_since = started_at
            if current_payload.get("date_basis") == "created_at":
                state.last_notified_at = None
                state.next_notification_at = None
                state.snoozed_until = None
        state.payload = {**current_payload, "person_name": person_name, "date_basis": "created_at"}
        state.save(
            update_fields=[
                "board_id",
                "workflow_id",
                "column_id",
                "card_title",
                "days_in_column",
                "current_position_since",
                "last_notified_at",
                "next_notification_at",
                "snoozed_until",
                "payload",
                "updated_at",
            ]
        )
        return state


class KanbanizeAlertSnoozeService:
    ALERT_TYPE = KanbanizeAlertAudit.ALERT_OVERDUE_RETURN

    def execute(self, raw_term: str, raw_date: str) -> KanbanizeCommandResult:
        term = (raw_term or "").strip()
        if not term:
            return KanbanizeCommandResult(False, "Erro: informe o card depois de 'prazo'.")

        snooze_until = self._parse_date(raw_date)
        if not snooze_until:
            return KanbanizeCommandResult(False, "Erro: informe a data no formato DD/MM ou DD/MM/AAAA.")

        state = self._find_state(term)
        if not state:
            return KanbanizeCommandResult(
                False,
                f"Erro: não encontrei alerta ativo para '{term}' em Desligamento > Aguardando Ativo.",
            )

        state.snoozed_until = snooze_until
        state.next_notification_at = self._next_allowed_after(snooze_until)
        state.save(update_fields=["snoozed_until", "next_notification_at", "updated_at"])
        return KanbanizeCommandResult(
            True,
            (
                f"Prazo registrado para {state.card_title or state.card_id} até "
                f"{timezone.localtime(snooze_until).strftime('%d/%m/%Y')}."
            ),
        )

    def _find_state(self, term: str) -> KanbanizeAlertState | None:
        normalized = KanbanizeArrivalCommandService()._normalize(term)
        states = KanbanizeAlertState.objects.filter(alert_type=self.ALERT_TYPE)
        if normalized.isdigit():
            state = states.filter(card_id=int(normalized)).first()
            if state:
                return state
        for state in states:
            if normalized in KanbanizeArrivalCommandService()._normalize(state.card_title or ""):
                return state
        return None

    def _parse_date(self, raw_date: str):
        text = (raw_date or "").strip()
        if not text:
            return None
        parts = text.split("/")
        if len(parts) not in {2, 3}:
            return None
        try:
            day = int(parts[0])
            month = int(parts[1])
            year = int(parts[2]) if len(parts) == 3 else timezone.localdate().year
            parsed = datetime(year, month, day, 9, 0, 0)
            aware = timezone.make_aware(parsed, timezone.get_current_timezone())
            if aware < timezone.now() and len(parts) == 2:
                aware = timezone.make_aware(datetime(year + 1, month, day, 9, 0, 0), timezone.get_current_timezone())
            return aware
        except ValueError:
            return None

    def _next_allowed_after(self, value):
        service = KanbanizeOverdueReturnAlertService()
        return service._next_allowed_notification(value)
