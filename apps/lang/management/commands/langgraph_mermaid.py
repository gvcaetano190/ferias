from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Exibe o Mermaid do grafo LangGraph do agente."

    def handle(self, *args, **options) -> None:
        try:
            from apps.lang.langgraph_app import lang_graph
        except ImportError as exc:
            raise CommandError(str(exc)) from exc

        graph = lang_graph.get_graph(xray=True)
        if hasattr(graph, "draw_mermaid"):
            self.stdout.write(graph.draw_mermaid())
            return
        raise CommandError("A versao instalada do LangGraph nao expoe draw_mermaid().")
