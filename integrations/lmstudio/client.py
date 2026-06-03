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

    def load_model(self, *, model: str | None = None) -> None:
        model_name = model or self.model
        url = f"{self._rest_base_url()}/api/v1/models/load"
        payloads = (
            {"model": model_name},
            {"modelKey": model_name},
            {"identifier": model_name},
        )
        last_error = ""
        for payload in payloads:
            try:
                response = requests.post(
                    url,
                    headers=self._headers(),
                    json=payload,
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
                return
            except requests.RequestException as exc:
                last_error = self._response_detail(exc)
        message = f"Modelo do LM Studio esta descarregado e nao consegui carregar automaticamente em {url}."
        if last_error:
            message = f"{message} Detalhe: {last_error}"
        raise LMStudioClientError(message)

    def chat(self, messages: list[dict[str, str]], *, temperature: float = 0.2) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        self._apply_reasoning_preferences(payload)
        return self._post("/chat/completions", payload)
    
    def chat_with_options(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        response_format: dict[str, Any] | None = None,
        enable_thinking: bool | None = None,
        reasoning_effort: str | None = None,
    ) -> dict[str, Any]:
        payload = {
            "model": model or self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if tools is not None:
            payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
        if response_format is not None:
            payload["response_format"] = response_format
        self._apply_reasoning_preferences(
            payload,
            enable_thinking=enable_thinking,
            reasoning_effort=reasoning_effort,
        )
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

    def _post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        retry_on_unloaded: bool = True,
    ) -> dict[str, Any]:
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
            detail = self._response_detail(exc)
            if retry_on_unloaded and self._is_model_unloaded_error(detail):
                self.load_model(model=str(payload.get("model") or self.model))
                return self._post(path, payload, retry_on_unloaded=False)
            message = f"Falha ao consultar LM Studio em {url}."
            if detail:
                message = f"{message} Detalhe: {detail}"
            raise LMStudioClientError(message) from exc
        except ValueError as exc:
            raise LMStudioClientError(f"LM Studio retornou JSON invalido em {url}.") from exc

    def _apply_reasoning_preferences(
        self,
        payload: dict[str, Any],
        *,
        enable_thinking: bool | None = None,
        reasoning_effort: str | None = None,
    ) -> None:
        resolved_enable_thinking = (
            bool(getattr(settings, "LMSTUDIO_ENABLE_THINKING", False))
            if enable_thinking is None
            else enable_thinking
        )
        resolved_reasoning_effort = (
            str(getattr(settings, "LMSTUDIO_REASONING_EFFORT", "none") or "none")
            if reasoning_effort is None
            else str(reasoning_effort or "none")
        )
        payload["enable_thinking"] = resolved_enable_thinking
        payload["chat_template_kwargs"] = {
            **dict(payload.get("chat_template_kwargs") or {}),
            "enable_thinking": resolved_enable_thinking,
        }
        payload["reasoning"] = {
            **dict(payload.get("reasoning") or {}),
            "effort": resolved_reasoning_effort,
        }

    def _rest_base_url(self) -> str:
        if self.base_url.endswith("/v1"):
            return self.base_url[:-3].rstrip("/")
        return self.base_url.rstrip("/")

    @staticmethod
    def _response_detail(exc: requests.RequestException) -> str:
        response = getattr(exc, "response", None)
        if response is None:
            return ""
        try:
            return response.text
        except Exception:
            return ""

    @staticmethod
    def _is_model_unloaded_error(detail: str) -> bool:
        normalized = detail.lower()
        return "model unloaded" in normalized or "modelo descarregado" in normalized
