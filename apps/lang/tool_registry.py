from __future__ import annotations

from typing import Any

from apps.lang.tools import (
    AdiarAlertaKanbanizeTool,
    AlterarColaboradorTool,
    AlterarStatusTotvsTool,
    ConsultarAguardandoAtivoKanbanizeTool,
    ConsultarAlertasKanbanizeTool,
    ConsultarEntregaEnvioKanbanizeTool,
    ConsultarStatusEntregaEnvioDocuSignTool,
    ConsultarDocuSignTermoTool,
    ConsultarFeriasColaboradorTool,
    ConsultarLogsBlockTool,
    ConsultarUltimaSincronizacaoTool,
    BaseTool,
    ConsultarAtivosNinjaTool,
    ConsultarColaboradorTool,
    ConsultarGestorTool,
    ConsultarTotvsTool,
    CriarColaboradorTool,
    CriarDocumentoTool,
    EscreverDocumentoTool,
    ExecutarFilaFinalBlockTool,
    ExecutarVerificacaoOperacionalTool,
    GerarTermoComodatoTool,
    GerarDashboardFeriasTool,
    LerDocumentoTool,
    ListarTemplatesDocumentoTool,
    ListarAusentesFeriasTool,
    ListarCapacidadesTool,
    ListarAgendaTasksTool,
    ListarFilaFinalBlockTool,
    ListarRetornosFeriasTool,
    ListarSaidasFeriasTool,
    NormalizarAtivoTool,
    PreverAcoesBlockTool,
    RegistrarChegadaKanbanizeTool,
    RetrieveMemoryTool,
    ResumirFeriasPeriodoTool,
    SearchDocsTool,
    SincronizarPlanilhaTool,
    ToolContext,
    ValidarTermoComodatoTool,
)
from apps.lang.tool_policy import ToolPolicyException, ToolPolicyService
from apps.lang.tool_health_service import ToolHealthService, ToolHealthException
from apps.lang.circuit_breaker import CircuitBreakerService, CircuitBreakerException


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}
        self.policy_service = ToolPolicyService()
        self.register(SearchDocsTool())
        self.register(RetrieveMemoryTool())
        self.register(ConsultarTotvsTool())
        self.register(ConsultarColaboradorTool())
        self.register(AlterarColaboradorTool())
        self.register(CriarColaboradorTool())
        self.register(ConsultarGestorTool())
        self.register(ConsultarAtivosNinjaTool())
        self.register(ListarSaidasFeriasTool())
        self.register(ListarRetornosFeriasTool())
        self.register(ListarAusentesFeriasTool())
        self.register(ConsultarFeriasColaboradorTool())
        self.register(ResumirFeriasPeriodoTool())
        self.register(PreverAcoesBlockTool())
        self.register(ConsultarUltimaSincronizacaoTool())
        self.register(ListarFilaFinalBlockTool())
        self.register(ListarAgendaTasksTool())
        self.register(ConsultarLogsBlockTool())
        self.register(GerarDashboardFeriasTool())
        self.register(ConsultarDocuSignTermoTool())
        self.register(ConsultarStatusEntregaEnvioDocuSignTool())
        self.register(LerDocumentoTool())
        self.register(EscreverDocumentoTool())
        self.register(CriarDocumentoTool())
        self.register(GerarTermoComodatoTool())
        self.register(NormalizarAtivoTool())
        self.register(ListarTemplatesDocumentoTool())
        self.register(ValidarTermoComodatoTool())
        self.register(RegistrarChegadaKanbanizeTool())
        self.register(AdiarAlertaKanbanizeTool())
        self.register(ConsultarAlertasKanbanizeTool())
        self.register(ConsultarAguardandoAtivoKanbanizeTool())
        self.register(ConsultarEntregaEnvioKanbanizeTool())
        self.register(SincronizarPlanilhaTool())
        self.register(ExecutarVerificacaoOperacionalTool())
        self.register(ExecutarFilaFinalBlockTool())
        self.register(AlterarStatusTotvsTool())
        self.register(ListarCapacidadesTool(tools_provider=self.list_tools))

    def register(self, tool: BaseTool) -> None:
        self._tools[tool.name] = tool

    def list_tools(self) -> list[dict[str, object]]:
        return [tool.metadata() for tool in self._tools.values()]

    def has_tool(self, name: str) -> bool:
        return name in self._tools

    def run(self, name: str, arguments: dict[str, Any], *, context: ToolContext) -> dict[str, Any]:
        if name not in self._tools:
            raise ValueError(f"Tool desconhecida: {name}")
            
        try:
            self.policy_service.enforce_policy(name, context)
        except ToolPolicyException as exc:
            return {
                "tool": name,
                "success": False,
                "message": str(exc),
            }
            
        should_defer_health_check = (
            self.policy_service.requires_confirmation(name)
            and not arguments.get("confirmed")
        )
        if not should_defer_health_check:
            try:
                ToolHealthService.validate_for_tool(name)
            except ToolHealthException as exc:
                CircuitBreakerService.record_failure(name)
                return {
                    "tool": name,
                    "success": False,
                    "message": str(exc),
                    "needs_confirmation": False
                }
            
        try:
            CircuitBreakerService.check_tool_is_open(name)
        except CircuitBreakerException as exc:
            return {
                "tool": name,
                "success": False,
                "message": str(exc),
                "needs_confirmation": False
            }
            
        tool = self._tools[name]
        # Overwrite requires_confirmation from policy if policy dictates it
        if self.policy_service.requires_confirmation(name):
            tool.requires_confirmation = True
            
        try:
            result = tool.run(arguments, context)
            CircuitBreakerService.record_success(name)
            return result
        except Exception as exc:
            CircuitBreakerService.record_failure(name)
            raise exc
