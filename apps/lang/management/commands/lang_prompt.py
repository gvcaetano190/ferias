from __future__ import annotations

from time import perf_counter

from django.core.management.base import BaseCommand, CommandError

from apps.lang.services import LangService


class Command(BaseCommand):
    help = "Envia um prompt simples para o agente usando o backend configurado."

    def add_arguments(self, parser) -> None:
        parser.add_argument("prompt", nargs="+", help="Texto enviado ao modelo.")
        parser.add_argument("--user-key", default="terminal", help="Chave do usuario para memoria e logs.")
        parser.add_argument("--session-key", default="", help="Chave opcional da sessao.")
        parser.add_argument(
            "--system",
            default=None,
            help="System prompt opcional.",
        )
        parser.add_argument(
            "--model",
            default=None,
            help="Identificador do modelo carregado no LM Studio para este teste.",
        )
        parser.add_argument(
            "--profile",
            choices=["fast", "normal", "thinking"],
            default="normal",
            help="Perfil de resposta do agente.",
        )
        parser.add_argument(
            "--direct",
            action="store_true",
            help="Forca resposta curta e direta, para reduzir elaboracao desnecessaria.",
        )
        parser.add_argument(
            "--fast",
            action="store_true",
            help="Usa configuracao de resposta curta com poucos tokens para testes rapidos.",
        )
        parser.add_argument(
            "--max-tokens",
            type=int,
            default=None,
            help="Limite maximo de tokens de saida.",
        )
        parser.add_argument(
            "--temperature",
            type=float,
            default=0.2,
            help="Temperatura da geracao.",
        )
        parser.add_argument(
            "--no-model-router",
            action="store_true",
            help="Desliga o roteamento orientado pelo modelo e usa apenas o roteador Python.",
        )
        parser.add_argument(
            "--no-memory-agent",
            action="store_true",
            help="Desliga o subagente que extrai memorias relevantes automaticamente.",
        )

    def handle(self, *args, **options) -> None:
        prompt = " ".join(options["prompt"]).strip()
        if not prompt:
            raise CommandError("Informe um texto para enviar ao agente.")

        system_prompt = options["system"]

        service = LangService()
        started_at = perf_counter()
        max_tokens = options["max_tokens"]
        temperature = options["temperature"]
        profile = options["profile"]
        if options["fast"]:
            profile = "fast"
        if profile == "fast" and max_tokens is None:
            max_tokens = 120
        if profile == "fast":
            temperature = min(temperature, 0.1)

        result = service.ask_with_metadata(
            prompt,
            user_key=options["user_key"],
            session_key=options["session_key"],
            system_prompt=system_prompt,
            profile=profile,
            direct=options["direct"] or profile == "fast",
            model=options["model"],
            temperature=temperature,
            max_tokens=max_tokens,
            use_model_router=not options["no_model_router"],
            use_memory_agent=not options["no_memory_agent"],
        )
        total_seconds = perf_counter() - started_at
        usage = result.get("usage") or {}
        completion_tokens = usage.get("completion_tokens")
        tokens_per_second = None
        if completion_tokens and result["elapsed_seconds"]:
            tokens_per_second = completion_tokens / result["elapsed_seconds"]

        self.stdout.write(self.style.SUCCESS("Resposta do agente:"))
        self.stdout.write(result["text"])
        self.stdout.write("")
        self.stdout.write(
            f"Tempo total: {total_seconds:.2f}s | Tempo da API: {(result['elapsed_seconds'] or 0):.2f}s | Modelo: {result['model']} | Perfil: {profile} | Temperatura: {temperature:.2f} | Max tokens: {max_tokens or 'default'}"
        )
        if usage:
            self.stdout.write(f"Uso retornado pela API: {usage}")
        if tokens_per_second is not None:
            self.stdout.write(f"Velocidade de saida: {tokens_per_second:.2f} tokens/s")
        if result.get("route_reason"):
            self.stdout.write(f"Decisao de rota: {result['route_reason']}")
