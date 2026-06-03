from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.lang.rag.knowledge_base import KnowledgeBase


class Command(BaseCommand):
    help = "Consulta o indice local de documentacao das APIs."

    def add_arguments(self, parser) -> None:
        parser.add_argument("query", nargs="+", help="Consulta em linguagem natural.")
        parser.add_argument("--top-k", type=int, default=5, help="Quantidade maxima de chunks.")

    def handle(self, *args, **options) -> None:
        query = " ".join(options["query"]).strip()
        if not query:
            raise CommandError("Informe uma consulta.")
        items = KnowledgeBase().search(query, top_k=options["top_k"])
        self.stdout.write(self.style.SUCCESS(f"Chunks encontrados: {len(items)}"))
        for item in items:
            preview = item["text"][:240].replace("\n", " ")
            metadata = item.get("metadata") or {}
            tags = ", ".join(metadata.get("tags") or [])
            self.stdout.write(
                f"- rrf={item.get('rrf_score', item['score'])} dense={item.get('dense_score', 0.0)} "
                f"sparse={item.get('sparse_score', 0.0)} "
                f"dense_rank={item.get('dense_rank', '-')} sparse_rank={item.get('sparse_rank', '-')} "
                f"source={item['source']} title={item['title']} "
                f"type={metadata.get('source_type', '-')} tags={tags or '-'}"
            )
            self.stdout.write(f"  {preview}")
