from __future__ import annotations

from typing import Any

from apps.lang.tools import (
    AdiarAlertaKanbanizeTool,
    AlterarStatusTotvsTool,
    ConsultarAlertasKanbanizeTool,
    ConsultarDocuSignTermoTool,
    ConsultarLogsBlockTool,
    ConsultarUltimaSincronizacaoTool,
    BaseTool,
    ConsultarAtivosNinjaTool,
    ConsultarColaboradorTool,
    ConsultarGestorTool,
    ConsultarTotvsTool,
    ExecutarFilaFinalBlockTool,
    ExecutarVerificacaoOperacionalTool,
    GerarDashboardFeriasTool,
    ListarAusentesFeriasTool,
    ListarCapacidadesTool,
    ListarAgendaTasksTool,
    ListarFilaFinalBlockTool,
    ListarRetornosFeriasTool,
    ListarSaidasFeriasTool,
    PreverAcoesBlockTool,
    RegistrarChegadaKanbanizeTool,
    RetrieveMemoryTool,
    ResumirFeriasPeriodoTool,
    SearchDocsTool,
    SincronizarPlanilhaTool,
    ToolContext,
)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}
        self.register(SearchDocsTool())
        self.register(RetrieveMemoryTool())
        self.register(ConsultarTotvsTool())
        self.register(ConsultarColaboradorTool())
        self.register(ConsultarGestorTool())
        self.register(ConsultarAtivosNinjaTool())
        self.register(ListarSaidasFeriasTool())
        self.register(ListarRetornosFeriasTool())
        self.register(ListarAusentesFeriasTool())
        self.register(ResumirFeriasPeriodoTool())
        self.register(PreverAcoesBlockTool())
        self.register(ConsultarUltimaSincronizacaoTool())
        self.register(ListarFilaFinalBlockTool())
        self.register(ListarAgendaTasksTool())
        self.register(ConsultarLogsBlockTool())
        self.register(GerarDashboardFeriasTool())
        self.register(ConsultarDocuSignTermoTool())
        self.register(RegistrarChegadaKanbanizeTool())
        self.register(AdiarAlertaKanbanizeTool())
        self.register(ConsultarAlertasKanbanizeTool())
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
        return self._tools[name].run(arguments, context)
