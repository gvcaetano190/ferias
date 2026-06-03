from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.lang.memory.service import MemoryService


class Command(BaseCommand):
    help = "Registra ou consulta memorias do agente."

    def add_arguments(self, parser) -> None:
        parser.add_argument("action", choices=["register", "retrieve"])
        parser.add_argument("--user-key", required=True, help="Chave do usuario.")
        parser.add_argument("--session-key", default="", help="Chave opcional da sessao.")
        parser.add_argument("--content", default="", help="Conteudo da memoria.")
        parser.add_argument("--query", default="", help="Texto de busca.")
        parser.add_argument("--memory-type", default="semantic", help="Tipo: semantic, episodic, procedural ou preference.")
        parser.add_argument("--category", default="project_context", help="Categoria da memoria.")
        parser.add_argument("--importance", type=int, default=3, help="Importancia da memoria.")
        parser.add_argument("--top-k", type=int, default=5, help="Limite de resultados.")

    def handle(self, *args, **options) -> None:
        service = MemoryService()
        if options["action"] == "register":
            if not options["content"]:
                raise CommandError("Use --content para registrar memoria.")
            stored, memory, reason = service.register(
                user_key=options["user_key"],
                session_key=options["session_key"],
                content=options["content"],
                memory_type=options["memory_type"],
                category=options["category"],
                importance=options["importance"],
                source_message=options["content"],
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"stored={stored} id={getattr(memory, 'id', None)} reason={reason}"
                )
            )
            return

        if not options["query"]:
            raise CommandError("Use --query para consultar memoria.")
        items = service.retrieve(
            user_key=options["user_key"],
            session_key=options["session_key"],
            query=options["query"],
            top_k=options["top_k"],
        )
        self.stdout.write(self.style.SUCCESS(f"Memorias encontradas: {len(items)}"))
        for item in items:
            self.stdout.write(
                f"- [{item.get('memory_type', 'semantic')}/{item['category']}] importance={item['importance']} confidence={item.get('confidence', 1.0)} content={item['content']}"
            )
