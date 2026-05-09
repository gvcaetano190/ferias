from __future__ import annotations

import time
from typing import Any

import requests
from django.conf import settings


class LMStudioClientError(RuntimeError):
    """Erro de integracao com o LM Studio."""


class LMStudioClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout_seconds: int | None = None,
    ) -> None:
        self.base_url = (base_url or settings.LMSTUDIO_BASE_URL).rstrip("/")
        self.model = model or settings.LMSTUDIO_MODEL
        self.api_key = api_key or settings.LMSTUDIO_API_KEY
        self.timeout_seconds = timeout_seconds or settings.LMSTUDIO_TIMEOUT_SECONDS

    def healthcheck(self) -> dict[str, Any]:
        return self._get("/models")

    def list_models(self) -> list[dict[str, Any]]:
        payload = self._get("/models")
        data = payload.get("data")
        return data if isinstance(data, list) else []

    def chat(self, messages: list[dict[str, str]], *, temperature: float = 0.2) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        return self._post("/chat/completions", payload)
    
    def chat_with_options(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        payload = {
            "model": model or self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        return self._post("/chat/completions", payload)

    def chat_text(self, messages: list[dict[str, str]], *, temperature: float = 0.2) -> str:
        payload = self.chat(messages, temperature=temperature)
        try:
            return payload["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, AttributeError, TypeError) as exc:
            raise LMStudioClientError("Resposta invalida recebida do LM Studio.") from exc

    def embeddings(
        self,
        input_texts: list[str],
        *,
        model: str | None = None,
    ) -> list[list[float]]:
        payload = {
            "model": model or getattr(settings, "LMSTUDIO_EMBEDDING_MODEL", self.model),
            "input": input_texts,
        }
        data = self._post("/embeddings", payload)
        try:
            items = sorted(data["data"], key=lambda item: item.get("index", 0))
            return [item["embedding"] for item in items]
        except (KeyError, TypeError) as exc:
            raise LMStudioClientError("Resposta invalida recebida do endpoint de embeddings.") from exc

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _get(self, path: str) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            response = requests.get(
                url,
                headers=self._headers(),
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            raise LMStudioClientError(f"Falha ao consultar LM Studio em {url}.") from exc
        except ValueError as exc:
            raise LMStudioClientError(f"LM Studio retornou JSON invalido em {url}.") from exc

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        started_at = time.perf_counter()
        try:
            response = requests.post(
                url,
                headers=self._headers(),
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
            elapsed_seconds = time.perf_counter() - started_at
            if isinstance(data, dict):
                data["_request_elapsed_seconds"] = elapsed_seconds
            return data
        except requests.RequestException as exc:
            detail = ""
            response = getattr(exc, "response", None)
            if response is not None:
                try:
                    detail = response.text
                except Exception:
                    detail = ""
            message = f"Falha ao consultar LM Studio em {url}."
            if detail:
                message = f"{message} Detalhe: {detail}"
            raise LMStudioClientError(message) from exc
        except ValueError as exc:
            raise LMStudioClientError(f"LM Studio retornou JSON invalido em {url}.") from exc
