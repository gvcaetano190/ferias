from __future__ import annotations

from time import perf_counter

from django.core.management.base import BaseCommand, CommandError

from apps.lang.services import LangService


class Command(BaseCommand):
    help = "Responde perguntas sobre APIs e documentacao local usando a rota guiada por indice."

    def add_arguments(self, parser) -> None:
        parser.add_argument("question", nargs="+", help="Pergunta sobre API ou documentacao.")
        parser.add_argument("--user-key", default="terminal", help="Chave do usuario.")
        parser.add_argument("--session-key", default="", help="Chave opcional da sessao.")
        parser.add_argument("--model", default=None, help="Modelo carregado no LM Studio.")
        parser.add_argument("--max-tokens", type=int, default=220, help="Limite maximo de tokens.")

    def handle(self, *args, **options) -> None:
        question = " ".join(options["question"]).strip()
        if not question:
            raise CommandError("Informe uma pergunta.")

        started_at = perf_counter()
        result = LangService().answer_docs_question(
            text=question,
            user_key=options["user_key"],
            session_key=options["session_key"],
            model=options["model"],
            max_tokens=options["max_tokens"],
        )
        total_seconds = perf_counter() - started_at

        self.stdout.write(self.style.SUCCESS("Resposta de documentacao:"))
        self.stdout.write(result["text"])
        self.stdout.write("")
        self.stdout.write(
            f"Tempo total: {total_seconds:.2f}s | Tempo da API: {(result['elapsed_seconds'] or 0):.2f}s | Modelo: {result['model']}"
        )
        if result.get("docs"):
            self.stdout.write("Fontes recuperadas:")
            for item in result["docs"]:
                self.stdout.write(f"- {item['source']} (score={item['score']})")
