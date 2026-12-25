"""Thin wrapper around the Ollama chat API.

Agents depend on the ChatModel protocol, not on Ollama, so tests can use a
scripted fake and the model can be swapped with one setting.
"""

from dataclasses import dataclass
from typing import Any, Protocol

import httpx
import ollama

from support_agent.config import get_settings
from support_agent.logging_setup import get_logger

logger = get_logger(__name__)

DEFAULT_NUM_CTX = 8192
DEFAULT_TIMEOUT_SECONDS = 180.0
_SERVER_ERRORS = (ollama.ResponseError, httpx.HTTPError, ConnectionError, TimeoutError)


class LLMError(RuntimeError):
    """The model server could not be reached, timed out, or returned an error."""


@dataclass(frozen=True)
class ToolCallRequest:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class LLMResponse:
    content: str
    tool_calls: tuple[ToolCallRequest, ...]
    prompt_tokens: int
    completion_tokens: int


class ChatModel(Protocol):
    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> LLMResponse: ...


def _parse(response: Any) -> LLMResponse:
    message = response.message
    calls = tuple(
        ToolCallRequest(
            name=str(call.function.name),
            arguments=dict(call.function.arguments or {}),
        )
        for call in (message.tool_calls or [])
    )
    return LLMResponse(
        content=message.content or "",
        tool_calls=calls,
        prompt_tokens=int(response.prompt_eval_count or 0),
        completion_tokens=int(response.eval_count or 0),
    )


class OllamaChatModel:
    """A ChatModel backed by a local Ollama server."""

    def __init__(
        self,
        model: str,
        temperature: float = 0.0,
        base_url: str = "http://localhost:11434",
        seed: int | None = None,
        num_ctx: int = DEFAULT_NUM_CTX,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        client: Any | None = None,
    ) -> None:
        self.model = model
        self.temperature = temperature
        self.seed = seed
        self.num_ctx = num_ctx
        if client is None:
            client = ollama.Client(host=base_url, timeout=timeout)
        self._client: Any = client

    def _options(self) -> dict[str, Any]:
        options: dict[str, Any] = {"temperature": self.temperature, "num_ctx": self.num_ctx}
        if self.seed is not None:
            options["seed"] = self.seed
        return options

    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> LLMResponse:
        try:
            response = self._client.chat(
                model=self.model,
                messages=messages,
                tools=tools or None,
                options=self._options(),
                stream=False,
            )
        except _SERVER_ERRORS as exc:
            raise LLMError(f"Ollama call failed for model {self.model}: {exc}") from exc
        return _parse(response)


def make_agent_model(seed: int | None = None) -> OllamaChatModel:
    """The model that plays the support agent, configured from settings."""
    settings = get_settings()
    return OllamaChatModel(
        settings.agent_model,
        temperature=settings.agent_temperature,
        base_url=settings.ollama_base_url,
        seed=seed,
    )


def make_customer_model(seed: int | None = None) -> OllamaChatModel:
    """The model that plays the simulated customer (used from Week 5)."""
    settings = get_settings()
    return OllamaChatModel(
        settings.customer_model,
        temperature=settings.customer_temperature,
        base_url=settings.ollama_base_url,
        seed=seed,
    )


def list_local_models(base_url: str | None = None) -> list[str]:
    """Names of the models installed in the local Ollama server."""
    host = base_url or get_settings().ollama_base_url
    try:
        listing = ollama.Client(host=host, timeout=10.0).list()
    except _SERVER_ERRORS as exc:
        raise LLMError(f"Cannot reach Ollama at {host}: {exc}") from exc
    return [m.model for m in listing.models if m.model]


def check_ollama() -> tuple[bool, str]:
    """Is the server up and the configured agent model installed? Returns (ok, message)."""
    settings = get_settings()
    try:
        installed = list_local_models()
    except LLMError as exc:
        return False, f"{exc}. Start it with `ollama serve` or open the Ollama app."
    if settings.agent_model not in installed:
        return False, (
            f"Model {settings.agent_model!r} is not installed. "
            f"Run: ollama pull {settings.agent_model}"
        )
    return True, f"Ollama is up and {settings.agent_model} is installed."
