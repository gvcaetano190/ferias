from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from apps.bot.queries import BotQueryService
from apps.lang.tools.base import BaseTool, ToolContext, MESES, _normalize_person_text, _parse_month_year, _parse_reference_date, _resolve_collaborator
from apps.totvs.services import TotvsIntegrationService
from django.conf import settings
from django.utils import timezone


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
    description = "Gera o dashboard de ferias e retorna o caminho do arquivo pronto."
    capability_group = "Relatorios"
    capability_examples = ["dashboard abril", "manda dashboard"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.reports.screenshot import DashboardScreenshotService
        raw = str(arguments.get("period") or arguments.get("query") or arguments.get("original_text") or "")
        month, year = _parse_month_year(raw)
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
        term = DocuSignTermRouter.extract_term(raw) or raw.strip().upper()
        try:
            result = DocuSignService().process_term(term)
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
        }


class RegistrarChegadaKanbanizeTool(BaseTool):
    name = "registrar_chegada_kanbanize"
    description = "Move um card de desligamento no Kanbanize para a coluna Done."
    capability_group = "Operacao"
    capability_examples = ["chegou PRINTI715"]
    requires_confirmation = True

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        from apps.kanbanize.services import KanbanizeArrivalCommandService
        raw = str(arguments.get("term") or arguments.get("query") or arguments.get("original_text") or "")
        if not arguments.get("confirmed"):
            return {"tool": self.name, "success": False, "needs_confirmation": True, "confirmation_kind": "action", "message": f"Confirma mover o card '{raw.strip()}' no Kanbanize para Done?", "action_summary": {"term": raw.strip(), "action": "move_card_done"}}
        result = KanbanizeArrivalCommandService().execute(raw)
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
