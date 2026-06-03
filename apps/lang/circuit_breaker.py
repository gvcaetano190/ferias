from __future__ import annotations

import logging
from django.core.cache import cache

logger = logging.getLogger(__name__)


class CircuitBreakerException(Exception):
    """Exceção lançada quando a tool está bloqueada pelo Circuit Breaker."""
    pass


class CircuitBreakerService:
    """
    Controla o estado de falhas consecutivas de ferramentas.
    Se uma ferramenta falhar X vezes seguidas dentro de Y segundos,
    o circuito "Abre" (bloqueia execuções) por Z segundos.
    """
    FAILURE_THRESHOLD = 3
    FAILURE_WINDOW_SECONDS = 300  # 5 minutos
    OPEN_STATE_SECONDS = 1800     # 30 minutos

    @classmethod
    def _get_failures_key(cls, tool_name: str) -> str:
        return f"circuit_breaker:failures:{tool_name}"

    @classmethod
    def _get_open_state_key(cls, tool_name: str) -> str:
        return f"circuit_breaker:open:{tool_name}"

    @classmethod
    def check_tool_is_open(cls, tool_name: str) -> None:
        """
        Verifica se o circuito está aberto para a ferramenta.
        Levanta CircuitBreakerException se estiver.
        """
        if cache.get(cls._get_open_state_key(tool_name)):
            raise CircuitBreakerException(
                f"A execução da ferramenta '{tool_name}' está temporariamente bloqueada "
                f"devido a múltiplas falhas consecutivas. Tente novamente mais tarde."
            )

    @classmethod
    def record_failure(cls, tool_name: str) -> None:
        """
        Registra uma falha para a ferramenta.
        Se atingir o limite, abre o circuito.
        """
        key = cls._get_failures_key(tool_name)
        failures = cache.get(key, 0)
        failures += 1
        
        if failures >= cls.FAILURE_THRESHOLD:
            logger.warning(
                f"[Circuit Breaker] Limite de falhas atingido ({failures}) para a tool '{tool_name}'. "
                f"Abrindo circuito por {cls.OPEN_STATE_SECONDS}s."
            )
            cache.set(cls._get_open_state_key(tool_name), True, timeout=cls.OPEN_STATE_SECONDS)
            cache.delete(key)  # Reseta a contagem de falhas
        else:
            cache.set(key, failures, timeout=cls.FAILURE_WINDOW_SECONDS)
            logger.warning(f"[Circuit Breaker] Falha registrada para '{tool_name}' ({failures}/{cls.FAILURE_THRESHOLD}).")

    @classmethod
    def record_success(cls, tool_name: str) -> None:
        """
        Registra um sucesso para a ferramenta.
        Zera o contador de falhas.
        """
        key = cls._get_failures_key(tool_name)
        if cache.get(key) is not None:
            cache.delete(key)
