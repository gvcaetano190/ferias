from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
from typing import Any

from apps.lang.bot_queries import BotQueryService
from apps.lang.tools.base import BaseTool, ToolContext, MESES, _normalize_person_text, _parse_month_year, _parse_reference_date, _resolve_collaborator
from apps.totvs.services import TotvsIntegrationService
from django.conf import settings
from django.utils import timezone


def _build_custom_field_maps(api) -> tuple[dict[Any, str], dict[Any, str]]:
    custom_fields_res = api._make_request("customFields")
    field_names: dict[Any, str] = {}
    dropdown_fields: set[Any] = set()
    if custom_fields_res and isinstance(custom_fields_res.get("dados"), list):
        for cf in custom_fields_res.get("dados"):
            fid = cf.get("field_id")
            name = str(cf.get("name") or "").lower()
            field_names[fid] = name
            if cf.get("type") == "dropdown" and any(
                key in name for key in ["processador", "memória", "memoria", "tipo"]
            ):
                dropdown_fields.add(fid)

    allowed_values_map: dict[Any, str] = {}
    for fid in dropdown_fields:
        av_res = api._make_request(f"customFields/{fid}/allowedValues")
        if av_res and av_res.get("sucesso"):
            for av in av_res.get("dados", []):
                vid = av.get("value_id")
                val = av.get("value")
                allowed_values_map[vid] = val
    return field_names, allowed_values_map


def _extract_card_equipment_data(
    card: dict[str, Any],
    *,
    field_names: dict[Any, str],
    allowed_values_map: dict[Any, str],
) -> dict[str, str]:
    extracted: dict[str, str] = {}
    for field in (card.get("custom_fields") or []):
        fid = field.get("field_id")
        fname = field_names.get(fid) or str(field.get("name") or "").lower()
        val = field.get("display_value") or field.get("value") or ""

        if not val and field.get("values"):
            first_val = field.get("values")[0]
            vid = first_val.get("value_id")
            if vid in allowed_values_map:
                val = allowed_values_map[vid]

        if "modelo" in fname and "monitor" not in fname:
            extracted["modelo"] = val
        elif "processador" in fname:
            extracted["processador"] = val
        elif "memória" in fname or "memoria" in fname:
            extracted["memoria"] = val
        elif "tipo" in fname and "equipamento" in fname:
            extracted["tipo"] = val
        elif "tipo" in fname and not extracted.get("tipo"):
            extracted["tipo"] = val
        elif "nome" in fname and "monitor" not in fname:
            extracted["nome"] = val
    return extracted


def _significant_tokens(value: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", _normalize_person_text(value))
    return [token for token in tokens if len(token) >= 3]


class PreverAcoesBlockTool(BaseTool):
    name = "prever_acoes_block"
    description = "Mostra a previsao de bloqueios e desbloqueios por data ou mes."
    capability_group = "Operacao"
    capability_examples = ["previsao hoje", "previsao de maio"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.block.preview_service import BlockPreviewService
        raw = str(arguments.get("query") or arguments.get("original_text") or "")
        service = BlockPreviewService()
        normalized = _normalize_person_text(raw)
        if any(nome in normalized for nome in MESES) or re.search(r"\b\d{1,2}/\d{4}\b", normalized):
            month, year = _parse_month_year(raw)
            data = service.previsualizar_verificacao_mes(month=month, year=year)
            return {"tool": self.name, "success": True, "period_type": "month", "month": month, "year": year, **data}
        reference_date = _parse_reference_date(raw)
        data = service.previsualizar_verificacao_block(reference_date=reference_date)
        return {"tool": self.name, "success": True, "period_type": "date", **data}


class ConsultarUltimaSincronizacaoTool(BaseTool):
    name = "consultar_ultima_sincronizacao"
    description = "Resume o ultimo sync da planilha, a verificacao operacional e o block do dia."
    capability_group = "Operacao"
    capability_examples = ["ultima sincronizacao", "teve erro no block hoje?"]

    def __init__(self, *, queries: BotQueryService | None = None) -> None:
        self.queries = queries or BotQueryService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        data = self.queries.ultima_sincronizacao()
        return {"tool": self.name, "success": True, **data}


class ListarFilaFinalBlockTool(BaseTool):
    name = "listar_fila_final_block"
    description = "Mostra a fila final pronta da verificacao operacional do block."
    capability_group = "Operacao"
    capability_examples = ["lista final", "fila final"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.block.preview_service import BlockPreviewService
        data = BlockPreviewService().ver_detalhes_verificacao_operacional()
        return {"tool": self.name, "success": True, **data}


class ListarAgendaTasksTool(BaseTool):
    name = "listar_agenda_tasks"
    description = "Lista as proximas tasks agendadas no sistema."
    capability_group = "Operacao"
    capability_examples = ["agenda", "proximas tasks"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from django_q.models import Schedule
        items = []
        for schedule in Schedule.objects.all().order_by("next_run"):
            items.append({
                "name": schedule.name,
                "next_run": schedule.next_run,
                "schedule_type": str(schedule.schedule_type) if schedule.schedule_type else "-",
                "repeats": schedule.repeats,
                "active": schedule.repeats != 0,
            })
        return {"tool": self.name, "success": True, "items": items, "count": len(items), "generated_at": timezone.now()}


class ConsultarLogsBlockTool(BaseTool):
    name = "consultar_logs_block"
    description = "Lista os logs recentes de processamentos e erros do block."
    capability_group = "Operacao"
    capability_examples = ["erros do block", "log da ultima execucao"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.block.models import BlockProcessing, BlockVerificationRun
        processings = list(BlockProcessing.objects.order_by("-executado_em")[:15])
        latest_run = BlockVerificationRun.objects.order_by("-started_at").first()
        return {
            "tool": self.name,
            "success": True,
            "latest_run": latest_run,
            "items": [{"usuario_ad": item.usuario_ad, "acao": item.acao, "resultado": item.resultado, "mensagem": item.mensagem, "executado_em": item.executado_em} for item in processings],
            "count": len(processings),
        }


class GerarDashboardFeriasTool(BaseTool):
    name = "gerar_dashboard_ferias"
    description = "Gera o dashboard ou relatorio de ferias. Extraia e informe os argumentos numericos 'month' e 'year' com base na data de hoje e no pedido do usuario (ex: mes passado)."
    capability_group = "Relatorios"
    capability_examples = ["dashboard abril", "manda dashboard", "quero um relatorio"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.reports.screenshot import DashboardScreenshotService
        month = arguments.get("month")
        year = arguments.get("year")
        
        if not month or not year:
            raw = str(arguments.get("period") or arguments.get("query") or arguments.get("original_text") or "")
            try:
                from integrations.lmstudio.client import LMStudioClient
                from datetime import date
                import json
                
                hoje = date.today()
                prompt = f'Hoje é {hoje}. O usuario disse: "{raw}". Extraia o mes e ano referentes ao pedido. Responda SOMENTE em JSON valido: {{"month": 4, "year": 2026}}. Sem nenhum outro texto.'
                response = LMStudioClient().chat_with_options(
                    [{"role": "user", "content": prompt}],
                    temperature=0.0,
                    max_tokens=60,
                    response_format={
                        "type": "json_schema",
                        "json_schema": {
                            "name": "dashboard_period",
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "month": {"type": "integer"},
                                    "year": {"type": "integer"},
                                },
                                "required": ["month", "year"],
                            },
                        },
                    },
                    enable_thinking=False,
                    reasoning_effort="none",
                )
                message = response["choices"][0]["message"]
                result_text = str(message.get("content") or message.get("reasoning_content") or "").strip()
                # Remove possible markdown ticks
                result_text = result_text.replace("```json", "").replace("```", "").strip()
                data = json.loads(result_text)
                month = data.get("month")
                year = data.get("year")
            except Exception:
                month, year = _parse_month_year(raw)
                
        month = int(month) if month else None
        year = int(year) if year else None
        
        try:
            image_bytes = DashboardScreenshotService().generate(month=month, year=year)
        except Exception as exc:
            return {"tool": self.name, "success": False, "month": month, "year": year, "message": f"Nao consegui gerar o dashboard agora: {exc}"}
        output_dir = settings.DATA_DIR / "lang_outputs"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / f"dashboard_{year:04d}_{month:02d}.jpg"
        Path(output_path).write_bytes(image_bytes)
        return {"tool": self.name, "success": True, "month": month, "year": year, "output_path": str(output_path), "file_name": output_path.name}


class ConsultarDocuSignTermoTool(BaseTool):
    name = "consultar_docusign_termo"
    description = "Consulta um termo no DocuSign e retorna status ou PDF concluido."
    capability_group = "Documentos"
    capability_examples = ["PRINTI823", "termo PRINTI823"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.docusign.services import DocuSignService, DocuSignTermRouter
        raw = str(arguments.get("term") or arguments.get("query") or arguments.get("original_text") or "")
        term = DocuSignTermRouter.extract_term(raw) or self._extract_term(raw)
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                result = executor.submit(DocuSignService().process_term, term).result()
        except Exception as exc:
            return {"tool": self.name, "success": False, "term": term, "status": "error", "message": f"DocuSign indisponivel ou nao configurado: {exc}", "pending_signers": [], "downloaded_file": "", "downloaded_path": ""}
        return {
            "tool": self.name,
            "success": result.status in {"completed", "pending", "unknown"},
            "term": result.term,
            "status": result.status,
            "message": result.message,
            "pending_signers": result.pending_signers or [],
            "downloaded_file": result.downloaded_file,
            "downloaded_path": str(result.downloaded_path) if result.downloaded_path else "",
            "needs_auth": result.needs_auth,
            "auth_url": result.auth_url or "",
            "auth_session_id": result.auth_session_id or "",
        }

    def _extract_term(self, raw: str) -> str:
        value = (raw or "").strip()
        if not value:
            return ""
        patterns = [
            r"^o\s+",
            r"^a\s+",
            r"^termo\s+do\s+",
            r"^termo\s+da\s+",
            r"^docusign\s+do\s+",
            r"^docusign\s+da\s+",
            r"\s+tem\s+termo\??$",
            r"\s+possui\s+termo\??$",
            r"\s+tem\s+docusign\??$",
            r"\s+possui\s+docusign\??$",
            r"\s+assinou\s+termo\??$",
            r"\s+tem\s+documento\??$",
            r"\?$",
        ]
        normalized = value
        for pattern in patterns:
            normalized = re.sub(pattern, " ", normalized, flags=re.IGNORECASE).strip()
        return " ".join(normalized.split())


class RegistrarChegadaKanbanizeTool(BaseTool):
    name = "registrar_chegada_kanbanize"
    description = "Move um card de desligamento no Kanbanize para a coluna Done."
    capability_group = "Operacao"
    capability_examples = ["chegou PRINTI715"]
    requires_confirmation = True

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.kanbanize.services import KanbanizeArrivalCommandService
        raw = str(arguments.get("term") or arguments.get("query") or arguments.get("original_text") or "")
        term = re.sub(r"^\s*chegou\s+", "", raw, flags=re.IGNORECASE).strip()
        if not arguments.get("confirmed"):
            return {"tool": self.name, "success": False, "needs_confirmation": True, "confirmation_kind": "action", "message": f"Confirma mover o card '{term}' no Kanbanize para Done?", "action_summary": {"term": term, "action": "move_card_done"}}
        result = KanbanizeArrivalCommandService().execute(term)
        return {"tool": self.name, "success": result.success, "message": result.message, "mentioned": result.mentioned or []}


class AdiarAlertaKanbanizeTool(BaseTool):
    name = "adiar_alerta_kanbanize"
    description = "Adia um alerta ativo do Kanbanize ate uma data."
    capability_group = "Operacao"
    capability_examples = ["prazo PRINTI715 09/05"]
    requires_confirmation = True

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.kanbanize.services import KanbanizeAlertSnoozeService
        raw = str(arguments.get("payload") or arguments.get("query") or arguments.get("original_text") or "")
        payload = raw.strip()
        if " " not in payload:
            return {"tool": self.name, "success": False, "message": "Use o formato: prazo PRINTI715 09/05"}
        termo, raw_date = payload.rsplit(" ", 1)
        if not arguments.get("confirmed"):
            return {"tool": self.name, "success": False, "needs_confirmation": True, "confirmation_kind": "action", "message": f"Confirma adiar o alerta de '{termo.strip()}' ate {raw_date.strip()}?", "action_summary": {"term": termo.strip(), "date": raw_date.strip(), "action": "snooze_alert"}}
        result = KanbanizeAlertSnoozeService().execute(termo.strip(), raw_date.strip())
        return {"tool": self.name, "success": result.success, "message": result.message, "mentioned": result.mentioned or []}


class ConsultarAlertasKanbanizeTool(BaseTool):
    name = "consultar_alertas_kanbanize"
    description = "Lista alertas ativos de devolucao atrasada no Kanbanize."
    capability_group = "Operacao"
    capability_examples = ["tem devolucao atrasada?", "alertas de retorno"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.kanbanize.models import KanbanizeAlertAudit, KanbanizeAlertState
        items = []
        for state in KanbanizeAlertState.objects.filter(alert_type=KanbanizeAlertAudit.ALERT_OVERDUE_RETURN).order_by("-updated_at")[:20]:
            items.append({
                "card_id": state.card_id,
                "card_title": state.card_title,
                "days_in_column": state.days_in_column,
                "next_notification_at": state.next_notification_at,
                "snoozed_until": state.snoozed_until,
                "updated_at": state.updated_at,
            })
        return {"tool": self.name, "success": True, "items": items, "count": len(items)}


class ConsultarAguardandoAtivoKanbanizeTool(BaseTool):
    name = "consultar_aguardando_ativo_kanbanize"
    description = "Lista todas as maquinas aguardando ativo no desligamento (Kanbanize)."
    capability_group = "Operacao"
    capability_examples = ["quantas maquinas estao voltando", "aguardando ativo kanbanize"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.core.models import OperationalSettings
        from apps.kanbanize.client import KanbanizeAPI
        from apps.kanbanize.services import KanbanizeArrivalCommandService, KanbanizeOverdueReturnAlertService
        from django.utils import timezone
        
        settings = OperationalSettings.get_solo()
        if not settings.kanbanize_base_url or not settings.kanbanize_api_key or not settings.kanbanize_board_id:
            return {"tool": self.name, "success": False, "message": "Kanbanize nao configurado no Admin."}
        
        board_id = settings.kanbanize_board_id
        api = KanbanizeAPI(settings.kanbanize_base_url, settings.kanbanize_api_key)
        
        service = KanbanizeArrivalCommandService()
        alert_service = KanbanizeOverdueReturnAlertService()
        resolved_flow = service._resolve_flow(api=api, board_id=board_id)
        
        workflow_id = resolved_flow.get("workflow_id")
        source_column_id = resolved_flow.get("source_column_id")
        
        if not workflow_id or not source_column_id:
            return {"tool": self.name, "success": False, "message": "Nao encontrei workflow Desligamento ou coluna Aguardando Ativo no Kanbanize."}
            
        result = api.buscar_cards_completos_paralelo(
            board_ids=[board_id],
            workflow_ids=[workflow_id],
            column_ids=[source_column_id],
            per_page=200,
            sem_detalhes=False
        )
        
        if not result.get("sucesso"):
            return {"tool": self.name, "success": False, "message": f"Erro na API Kanbanize: {result.get('mensagem')}"}
            
        field_names, allowed_values_map = _build_custom_field_maps(api)

        cards = result.get("dados") or []
        items = []
        for card in cards:
            extracted = _extract_card_equipment_data(
                card,
                field_names=field_names,
                allowed_values_map=allowed_values_map,
            )
            
            person_name = extracted.get("nome") or alert_service._extract_person_name(card, settings.kanbanize_person_name_field_id)
            
            created_at_raw = card.get("in_current_position_since") or card.get("created_at")
            created_at = alert_service._parse_position_since(created_at_raw)
            days_in_column = max((timezone.now() - created_at).days, 0) if created_at else 0
                    
            items.append({
                "card_title": card.get("title") or f"Card {card.get('card_id')}",
                "modelo": extracted.get("modelo") or "N/A",
                "processador": extracted.get("processador") or "N/A",
                "memoria": extracted.get("memoria") or "N/A",
                "tipo": extracted.get("tipo") or "N/A",
                "nome_colaborador": person_name,
                "dias_aguardando": days_in_column
            })
            
        return {"tool": self.name, "success": True, "items": items, "count": len(items)}


class ConsultarEntregaEnvioKanbanizeTool(BaseTool):
    name = "consultar_entrega_envio_kanbanize"
    description = "Lista os cards de Entrega / Envio nas colunas Na Logistica, Aguardando Retirar (Presencial) e Recebido pelo Colaborador."
    capability_group = "Operacao"
    capability_examples = [
        "quais cards estao na logistica",
        "entrega envio presencial",
        "recebido pelo colaborador",
    ]

    COLUMN_ALIASES = {
        "Na Logistica": ("na logistica", "na logística", "logistica", "logística"),
        "Aguardando Retirar (Presencial)": (
            "aguardando retirar",
            "aguardando presencial",
            "presencial",
            "retirar presencial",
        ),
        "Recebido pelo Colaborador": (
            "recebido pelo colaborador",
            "recebido",
            "colaborador recebeu",
        ),
    }

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.core.models import OperationalSettings
        from apps.kanbanize.client import KanbanizeAPI
        from apps.kanbanize.services import (
            KanbanizeDeliveryBoardService,
            KanbanizeOverdueReturnAlertService,
        )

        settings = OperationalSettings.get_solo()
        if not settings.kanbanize_base_url or not settings.kanbanize_api_key or not settings.kanbanize_board_id:
            return {"tool": self.name, "success": False, "message": "Kanbanize nao configurado no Admin."}

        raw_query = str(arguments.get("query") or arguments.get("original_text") or "")
        selected_columns = self._select_columns(raw_query)

        board_id = settings.kanbanize_board_id
        api = KanbanizeAPI(settings.kanbanize_base_url, settings.kanbanize_api_key)
        service = KanbanizeDeliveryBoardService()
        result = service.list_cards(
            api=api,
            board_id=board_id,
            column_names=selected_columns,
        )
        if not result.get("success"):
            return {"tool": self.name, "success": False, "message": result.get("message")}

        field_names, allowed_values_map = _build_custom_field_maps(api)
        alert_service = KanbanizeOverdueReturnAlertService()

        columns = []
        total_cards = 0
        for column in result.get("columns") or []:
            items = []
            for card in column.get("cards") or []:
                extracted = _extract_card_equipment_data(
                    card,
                    field_names=field_names,
                    allowed_values_map=allowed_values_map,
                )
                person_name = extracted.get("nome") or alert_service._extract_person_name(
                    card,
                    settings.kanbanize_person_name_field_id,
                )
                created_at_raw = card.get("in_current_position_since") or card.get("created_at")
                created_at = alert_service._parse_position_since(created_at_raw)
                days_in_column = max((timezone.now() - created_at).days, 0) if created_at else 0
                items.append(
                    {
                        "card_id": card.get("card_id"),
                        "card_title": card.get("title") or f"Card {card.get('card_id')}",
                        "column_name": column.get("name"),
                        "nome_colaborador": person_name,
                        "modelo": extracted.get("modelo") or "N/A",
                        "processador": extracted.get("processador") or "N/A",
                        "memoria": extracted.get("memoria") or "N/A",
                        "tipo": extracted.get("tipo") or "N/A",
                        "dias_na_coluna": days_in_column,
                    }
                )

            total_cards += len(items)
            columns.append(
                {
                    "name": column.get("name"),
                    "column_id": column.get("column_id"),
                    "items": sorted(items, key=lambda item: str(item.get("card_title") or "")),
                    "count": len(items),
                }
            )

        return {
            "tool": self.name,
            "success": True,
            "workflow_name": result.get("workflow_name"),
            "workflow_id": result.get("workflow_id"),
            "columns": columns,
            "count": total_cards,
        }

    def _select_columns(self, raw_query: str) -> list[str]:
        normalized = _normalize_person_text(raw_query)
        selected = []
        for column_name, aliases in self.COLUMN_ALIASES.items():
            if any(alias in normalized for alias in aliases):
                selected.append(column_name)
        return selected or list(self.COLUMN_ALIASES.keys())


class ConsultarStatusEntregaEnvioDocuSignTool(BaseTool):
    name = "consultar_status_entrega_envio_docusign"
    description = "Consulta o status do DocuSign para os cards de Entrega / Envio e valida nome e maquina do card."
    capability_group = "Documentos"
    capability_examples = [
        "consultar status dos termos das 3 colunas",
        "verificar docusign na logistica e recebido pelo colaborador",
    ]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.core.models import OperationalSettings
        from apps.docusign.services import DocuSignService
        from apps.kanbanize.client import KanbanizeAPI
        from apps.kanbanize.services import KanbanizeDeliveryBoardService, KanbanizeOverdueReturnAlertService

        settings = OperationalSettings.get_solo()
        if not settings.kanbanize_base_url or not settings.kanbanize_api_key or not settings.kanbanize_board_id:
            return {"tool": self.name, "success": False, "message": "Kanbanize nao configurado no Admin."}

        raw_query = str(arguments.get("query") or arguments.get("original_text") or "")
        selected_columns = ConsultarEntregaEnvioKanbanizeTool()._select_columns(raw_query)
        board_id = settings.kanbanize_board_id
        api = KanbanizeAPI(settings.kanbanize_base_url, settings.kanbanize_api_key)
        board_result = KanbanizeDeliveryBoardService().list_cards(
            api=api,
            board_id=board_id,
            column_names=selected_columns,
        )
        if not board_result.get("success"):
            return {"tool": self.name, "success": False, "message": board_result.get("message")}

        field_names, allowed_values_map = _build_custom_field_maps(api)
        alert_service = KanbanizeOverdueReturnAlertService()
        cards: list[dict[str, Any]] = []
        search_requests: list[dict[str, Any]] = []

        for column in board_result.get("columns") or []:
            for card in column.get("cards") or []:
                extracted = _extract_card_equipment_data(
                    card,
                    field_names=field_names,
                    allowed_values_map=allowed_values_map,
                )
                card_info = {
                    "card_id": card.get("card_id"),
                    "card_title": card.get("title") or f"Card {card.get('card_id')}",
                    "column_name": column.get("name"),
                    "nome_colaborador": extracted.get("nome")
                    or alert_service._extract_person_name(card, settings.kanbanize_person_name_field_id),
                    "modelo": extracted.get("modelo") or "N/A",
                    "processador": extracted.get("processador") or "N/A",
                    "memoria": extracted.get("memoria") or "N/A",
                    "tipo": extracted.get("tipo") or "N/A",
                }
                card_index = len(cards)
                cards.append(card_info)
                for candidate in self._build_search_candidates(card_info):
                    search_requests.append(
                        {
                            "card_index": card_index,
                            "term": candidate,
                        }
                    )

        if not search_requests:
            return {
                "tool": self.name,
                "success": True,
                "columns": [],
                "count": 0,
                "message": "Nao encontrei cards nas colunas selecionadas.",
            }

        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                search_results = executor.submit(
                    lambda: DocuSignService().process_terms(
                        [item["term"] for item in search_requests],
                        download_completed=False,
                    )
                ).result()
        except Exception as exc:
            return {
                "tool": self.name,
                "success": False,
                "message": f"DocuSign indisponivel ou nao configurado: {exc}",
            }

        grouped_matches: dict[int, list[dict[str, Any]]] = {}
        needs_auth_payload: dict[str, Any] | None = None
        for request, result in zip(search_requests, search_results):
            grouped_matches.setdefault(request["card_index"], []).append(
                {"term": request["term"], "result": result}
            )
            if getattr(result, "needs_auth", False) and needs_auth_payload is None:
                needs_auth_payload = {
                    "needs_auth": True,
                    "auth_url": result.auth_url or "",
                    "auth_session_id": result.auth_session_id or "",
                    "message": result.message,
                }

        columns_map: dict[str, list[dict[str, Any]]] = {
            column.get("name"): [] for column in board_result.get("columns") or []
        }
        status_summary = {"completed": 0, "pending": 0, "not_found": 0, "mismatch": 0, "unknown": 0}

        for index, card in enumerate(cards):
            resolved = self._resolve_best_docusign_match(card, grouped_matches.get(index, []))
            status_summary[resolved["status"]] = status_summary.get(resolved["status"], 0) + 1
            columns_map.setdefault(card["column_name"], []).append({**card, **resolved})

        columns = []
        for column in board_result.get("columns") or []:
            items = columns_map.get(column.get("name"), [])
            columns.append(
                {
                    "name": column.get("name"),
                    "column_id": column.get("column_id"),
                    "items": items,
                    "count": len(items),
                }
            )

        payload = {
            "tool": self.name,
            "success": True,
            "workflow_name": board_result.get("workflow_name"),
            "workflow_id": board_result.get("workflow_id"),
            "columns": columns,
            "count": len(cards),
            "summary": status_summary,
        }
        if needs_auth_payload:
            payload.update(needs_auth_payload)
        return payload

    def _build_search_candidates(self, card: dict[str, Any]) -> list[str]:
        candidates: list[str] = []
        title = str(card.get("card_title") or "").strip()
        name = str(card.get("nome_colaborador") or "").strip()
        model = str(card.get("modelo") or "").strip()

        code_match = re.search(r"\b(printi\d+)\b", title, re.IGNORECASE)
        if code_match:
            candidates.append(code_match.group(1).upper())
        if title:
            candidates.append(title)
        if name:
            candidates.append(name)
        if name and model and model.upper() != "N/A":
            candidates.append(f"{name} {model}")

        deduped = []
        seen = set()
        for candidate in candidates:
            key = candidate.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            deduped.append(candidate.strip())
        return deduped

    def _resolve_best_docusign_match(self, card: dict[str, Any], matches: list[dict[str, Any]]) -> dict[str, Any]:
        valid_statuses = {"completed", "pending", "unknown"}
        valid_match = None
        first_found = None
        for match in matches:
            result = match.get("result")
            if result.status not in valid_statuses:
                continue
            first_found = first_found or match
            if self._row_matches_card(card, getattr(result, "matched_row_text", "") or ""):
                valid_match = match
                break

        if valid_match:
            result = valid_match["result"]
            return {
                "status": result.status,
                "searched_term": valid_match["term"],
                "docusign_message": result.message,
                "pending_signers": result.pending_signers or [],
                "matched_row_text": result.matched_row_text or "",
                "validated_match": True,
            }

        if first_found:
            result = first_found["result"]
            return {
                "status": "mismatch",
                "searched_term": first_found["term"],
                "docusign_message": (
                    "Encontrei um documento no DocuSign, mas ele nao bateu com nome e maquina do card."
                ),
                "pending_signers": result.pending_signers or [],
                "matched_row_text": result.matched_row_text or "",
                "validated_match": False,
            }

        last_result = matches[-1]["result"] if matches else None
        return {
            "status": "not_found",
            "searched_term": matches[0]["term"] if matches else "",
            "docusign_message": last_result.message if last_result else "Nao encontrei documento no DocuSign para este card.",
            "pending_signers": [],
            "matched_row_text": getattr(last_result, "matched_row_text", "") if last_result else "",
            "validated_match": False,
        }

    def _row_matches_card(self, card: dict[str, Any], row_text: str) -> bool:
        normalized_row = _normalize_person_text(row_text)
        if not normalized_row:
            return False

        title = str(card.get("card_title") or "")
        name = str(card.get("nome_colaborador") or "")
        model = str(card.get("modelo") or "")

        code_match = re.search(r"\b(printi\d+)\b", title, re.IGNORECASE)
        machine_ok = False
        if code_match:
            machine_ok = code_match.group(1).lower() in normalized_row
        else:
            machine_tokens = _significant_tokens(f"{title} {model}")
            machine_ok = any(token in normalized_row for token in machine_tokens[:5])

        name_tokens = _significant_tokens(name)
        name_hits = sum(1 for token in name_tokens if token in normalized_row)
        name_ok = name_hits >= 2 or (name and _normalize_person_text(name) in normalized_row)
        return machine_ok and name_ok


class SincronizarPlanilhaTool(BaseTool):
    name = "sincronizar_planilha"
    description = "Executa a sincronizacao da planilha para o banco local."
    capability_group = "Operacao"
    capability_examples = ["sincronizar", "roda sync"]
    requires_confirmation = True

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.sync.tasks import run_spreadsheet_sync
        if not arguments.get("confirmed"):
            return {"tool": self.name, "success": False, "needs_confirmation": True, "confirmation_kind": "action", "message": "Confirma executar a sincronizacao da planilha agora?", "action_summary": {"action": "sync_spreadsheet"}}
        result = run_spreadsheet_sync(notify=False)
        return {"tool": self.name, "success": True, "result": result}


class ExecutarVerificacaoOperacionalTool(BaseTool):
    name = "executar_verificacao_operacional"
    description = "Executa a verificacao operacional para montar a fila do block."
    capability_group = "Operacao"
    capability_examples = ["verificacao operacional", "rodar preflight"]
    requires_confirmation = True

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.block.tasks import run_operational_verification
        if not arguments.get("confirmed"):
            return {"tool": self.name, "success": False, "needs_confirmation": True, "confirmation_kind": "action", "message": "Confirma executar a verificacao operacional agora?", "action_summary": {"action": "run_operational_verification"}}
        result = run_operational_verification(notify=False)
        return {"tool": self.name, "success": True, "result": result}


class ExecutarFilaFinalBlockTool(BaseTool):
    name = "executar_fila_final_block"
    description = "Executa a fila final de bloqueios e desbloqueios."
    capability_group = "Operacao"
    capability_examples = ["executar block", "aplicar fila final"]
    requires_confirmation = True

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.block.tasks import run_block_verification
        if not arguments.get("confirmed"):
            return {"tool": self.name, "success": False, "needs_confirmation": True, "confirmation_kind": "action", "message": "Confirma executar a fila final de bloqueios/desbloqueios agora?", "action_summary": {"action": "run_final_block_queue"}}
        result = run_block_verification(notify=False, require_operational_queue=True)
        return {"tool": self.name, "success": True, "result": result}


class AlterarStatusTotvsTool(BaseTool):
    name = "alterar_status_totvs"
    description = "Bloqueia ou desbloqueia um colaborador no TOTVS com confirmacao."
    capability_group = "Operacao"
    capability_examples = ["totvs bloquear maria", "totvs desbloquear joao"]
    requires_confirmation = True

    def __init__(self, *, queries: BotQueryService | None = None, totvs_service: TotvsIntegrationService | None = None) -> None:
        self.queries = queries or BotQueryService()
        self.totvs_service = totvs_service or TotvsIntegrationService()

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        raw = str(arguments.get("term") or arguments.get("query") or arguments.get("original_text") or "").strip()
        normalized = _normalize_person_text(raw)
        active = True
        if "bloque" in normalized and "desbloque" not in normalized:
            active = False
        term = re.sub(r"^totvs\s+", " ", raw, flags=re.IGNORECASE).strip()
        term = re.sub(r"^bloquear\s+|^desbloquear\s+|^desbloquar\s+", " ", term, flags=re.IGNORECASE).strip()
        term = re.sub(r"^no\s+totvs\s+|^do\s+totvs\s+", " ", term, flags=re.IGNORECASE).strip()
        if not term:
            return {"tool": self.name, "success": False, "message": "Informe o colaborador para alterar no TOTVS."}
        colaborador, candidates, resolution_status = _resolve_collaborator(term, self.queries)
        if resolution_status == "multiple":
            return {"tool": self.name, "success": False, "needs_confirmation": True, "message": "Encontrei mais de um colaborador parecido com esse nome. Confirme qual deles voce quer alterar no TOTVS:", "term": term, "candidates": [{"nome": item.nome, "email": item.email, "login_ad": item.login_ad} for item in candidates]}
        if not colaborador:
            return {"tool": self.name, "success": False, "message": f"Nao encontrei colaborador para '{term}'."}
        if not arguments.get("confirmed"):
            action_label = "desbloquear" if active else "bloquear"
            return {
                "tool": self.name,
                "success": False,
                "needs_confirmation": True,
                "confirmation_kind": "action",
                "message": f"Confirma {action_label} {colaborador.nome} no TOTVS?",
                "action_summary": {"action": action_label, "nome": colaborador.nome, "login_ad": colaborador.login_ad, "active": active, "term": colaborador.nome},
            }
        resolved = self.totvs_service.atualizar_status_usuario(identifier=colaborador.login_ad or colaborador.email or term, active=active)
        return {
            "tool": self.name,
            "success": True,
            "colaborador": {"nome": colaborador.nome, "email": colaborador.email, "login_ad": colaborador.login_ad},
            "totvs": {"identifier": resolved.identifier, "user_id": resolved.user_id, "username": resolved.username, "active": resolved.active, "status": resolved.status, "found": resolved.found},
        }
