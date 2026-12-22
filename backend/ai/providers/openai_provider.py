import asyncio
import json
import logging
from typing import Any, Literal

import httpx

from ai.config import AISettings
from ai.errors import (
    AIConfigurationError,
    AIInvalidResponseError,
    AIProviderAuthenticationError,
    AIProviderRateLimitError,
    AIProviderRefusalError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    AIServiceError,
)
from ai.providers.base import AgentProviderTurn, ProviderResult, ProviderToolCall

logger = logging.getLogger(__name__)


class OpenAIProvider:
    provider_name = "openai"
    endpoint = "https://api.openai.com/v1/responses"

    def __init__(
        self,
        settings: AISettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_delay_seconds: float = 0.2,
    ):
        self.api_key = settings.api_key
        self.model = settings.model
        self.timeout_seconds = settings.timeout_seconds
        self.max_output_tokens = settings.max_output_tokens
        self.transport = transport
        self.retry_delay_seconds = retry_delay_seconds

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        response_schema: dict,
        max_output_tokens: int | None = None,
    ) -> ProviderResult:
        payload = {
            "model": self.model,
            "store": False,
            "max_output_tokens": min(
                max_output_tokens or self.max_output_tokens,
                self.max_output_tokens,
            ),
            "input": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "strict": True,
                    "schema": response_schema,
                }
            },
        }
        body = await self._create_response(payload)
        return _parse_response(body, self.model)

    async def generate_tool_turn(
        self,
        *,
        system_prompt: str,
        input_items: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_output_tokens: int,
        tool_choice: Literal["auto", "none"] = "auto",
    ) -> AgentProviderTurn:
        payload: dict[str, Any] = {
            "model": self.model,
            "store": False,
            "max_output_tokens": max_output_tokens,
            "instructions": system_prompt,
            "input": input_items,
            "tool_choice": tool_choice,
            "parallel_tool_calls": False,
        }
        if tools:
            payload["tools"] = tools
        body = await self._create_response(payload)
        return _parse_agent_turn(body, self.model)

    async def _create_response(self, payload: dict[str, Any]) -> Any:
        if not self.api_key:
            raise AIConfigurationError()
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self.transport,
        ) as client:
            for attempt in range(2):
                try:
                    response = await client.post(
                        self.endpoint,
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                except httpx.TimeoutException as exc:
                    if attempt == 0:
                        await asyncio.sleep(self.retry_delay_seconds)
                        continue
                    logger.warning("OpenAI request timed out after retry")
                    raise AIProviderTimeoutError() from exc
                except httpx.RequestError as exc:
                    if attempt == 0:
                        await asyncio.sleep(self.retry_delay_seconds)
                        continue
                    logger.warning("OpenAI connection failed after retry")
                    raise AIProviderUnavailableError() from exc

                if response.status_code in (401, 403):
                    raise AIProviderAuthenticationError()
                if response.status_code == 429:
                    raise AIProviderRateLimitError(
                        retry_after=_retry_after(response.headers.get("Retry-After"))
                    )
                if response.status_code == 408 or response.status_code >= 500:
                    if attempt == 0:
                        await asyncio.sleep(self.retry_delay_seconds)
                        continue
                    logger.warning(
                        "OpenAI returned a transient HTTP status after retry: %s",
                        response.status_code,
                    )
                    raise AIProviderUnavailableError()
                if response.is_error:
                    raise AIServiceError()

                try:
                    body = response.json()
                except ValueError as exc:
                    raise AIInvalidResponseError() from exc

                return body

        raise AIProviderUnavailableError()

    async def close(self) -> None:
        return None


def _retry_after(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return max(int(value), 0)
    except ValueError:
        return None


def _parse_response(body: Any, model: str) -> ProviderResult:
    if not isinstance(body, dict) or body.get("status") != "completed":
        raise AIInvalidResponseError()

    output = body.get("output")
    if not isinstance(output, list):
        raise AIInvalidResponseError()

    output_text: list[str] = []
    for item in output:
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        contents = item.get("content")
        if not isinstance(contents, list):
            raise AIInvalidResponseError()
        for content in contents:
            if not isinstance(content, dict):
                continue
            if content.get("type") == "refusal":
                raise AIProviderRefusalError()
            if content.get("type") == "output_text" and isinstance(
                content.get("text"), str
            ):
                output_text.append(content["text"])

    if not output_text:
        raise AIInvalidResponseError()

    return ProviderResult(
        text="\n".join(output_text),
        provider="openai",
        model=model,
        input_tokens=_usage_token(body, "input_tokens"),
        output_tokens=_usage_token(body, "output_tokens"),
    )


def _parse_agent_turn(body: Any, model: str) -> AgentProviderTurn:
    if not isinstance(body, dict) or body.get("status") != "completed":
        raise AIInvalidResponseError()
    output_items = body.get("output")
    if not isinstance(output_items, list):
        raise AIInvalidResponseError()

    text_parts: list[str] = []
    tool_calls: list[ProviderToolCall] = []
    for item in output_items:
        if not isinstance(item, dict):
            raise AIInvalidResponseError()
        item_type = item.get("type")
        if item_type == "function_call":
            call_id = item.get("call_id")
            name = item.get("name")
            arguments = item.get("arguments")
            if not all(isinstance(value, str) and value for value in (call_id, name)):
                raise AIInvalidResponseError()
            if not isinstance(arguments, str):
                raise AIInvalidResponseError()
            if len(call_id) > 200 or len(name) > 100 or len(arguments) > 8000:
                raise AIInvalidResponseError()
            tool_calls.append(ProviderToolCall(call_id, name, arguments))
        elif item_type == "message":
            contents = item.get("content")
            if not isinstance(contents, list):
                raise AIInvalidResponseError()
            for content in contents:
                if not isinstance(content, dict):
                    raise AIInvalidResponseError()
                if content.get("type") == "refusal":
                    raise AIProviderRefusalError()
                if content.get("type") == "output_text" and isinstance(
                    content.get("text"), str
                ):
                    text_parts.append(content["text"])

    text = "\n".join(text_parts).strip() or None
    if text is None and not tool_calls:
        raise AIInvalidResponseError()
    return AgentProviderTurn(
        text=text,
        tool_calls=tool_calls,
        output_items=output_items,
        usage=ProviderResult(
            text=text or "",
            provider="openai",
            model=model,
            input_tokens=_usage_token(body, "input_tokens"),
            output_tokens=_usage_token(body, "output_tokens"),
        ),
    )


def _usage_token(body: dict[str, Any], key: str) -> int | None:
    usage = body.get("usage", {})
    if usage is None:
        usage = {}
    if not isinstance(usage, dict):
        raise AIInvalidResponseError()
    value = usage.get(key)
    return value if type(value) is int and value >= 0 else None
