import json
import math
import re
from typing import Literal, TypeVar

from pydantic import BaseModel

from ai.config import AISettings
from ai.errors import (
    AIConfigurationError,
    AIInputTooLongError,
    AITokenBudgetExceededError,
)
from ai.providers.base import (
    AgentProviderTurn,
    LLMProvider,
    ProviderResult,
    ToolCallingLLMProvider,
)
from ai.validators.response_validator import validate_response

ResponseModel = TypeVar("ResponseModel", bound=BaseModel)
EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
NORTH_AMERICAN_PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\w)"
)


class AIService:
    def __init__(
        self,
        provider: LLMProvider,
        settings: AISettings,
        *,
        token_budget: int | None = None,
    ):
        if token_budget is not None and token_budget <= 0:
            raise ValueError("token_budget must be positive")
        self.provider = provider
        self.settings = settings
        self.token_budget = token_budget
        self._token_budget_used = 0
        self.input_tokens_used = 0
        self.output_tokens_used = 0

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        response_model: type[ResponseModel],
    ) -> tuple[ResponseModel, ProviderResult]:
        if len(system_prompt) + len(user_prompt) > self.settings.max_input_length:
            raise AIInputTooLongError()

        response_schema = response_model.model_json_schema()
        estimated_input = _estimate_tokens(
            system_prompt
            + user_prompt
            + json.dumps(response_schema, ensure_ascii=True, separators=(",", ":"))
        )
        max_output_tokens = self._available_output_tokens(
            estimated_input,
            self.settings.max_output_tokens,
        )
        provider_arguments = {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "schema_name": schema_name,
            "response_schema": response_schema,
        }
        if self.token_budget is not None:
            result = await self.provider.generate_structured(
                **provider_arguments,
                max_output_tokens=max_output_tokens,
            )
        else:
            result = await self.provider.generate_structured(**provider_arguments)
        if self.token_budget is not None:
            self._record_usage(result, estimated_input)
        return validate_response(result.text, response_model), result

    async def generate_tool_turn(
        self,
        *,
        system_prompt: str,
        input_items: list[dict],
        tools: list[dict],
        max_output_tokens: int,
        tool_choice: Literal["auto", "none"],
    ) -> AgentProviderTurn:
        if not isinstance(self.provider, ToolCallingLLMProvider):
            raise AIConfigurationError()
        serialized_input = json.dumps(
            {"input": input_items, "tools": tools},
            ensure_ascii=True,
            separators=(",", ":"),
        )
        request_size = len(system_prompt) + len(serialized_input)
        if request_size > self.settings.max_input_length:
            raise AIInputTooLongError()
        estimated_input = _estimate_tokens(system_prompt + serialized_input)
        bounded_output_tokens = self._available_output_tokens(
            estimated_input,
            max_output_tokens,
        )
        result = await self.provider.generate_tool_turn(
            system_prompt=system_prompt,
            input_items=input_items,
            tools=tools,
            max_output_tokens=bounded_output_tokens,
            tool_choice=tool_choice,
        )
        if self.token_budget is not None:
            self._record_usage(result.usage, estimated_input)
        return result

    def _available_output_tokens(
        self,
        estimated_input_tokens: int,
        requested_output_tokens: int,
    ) -> int:
        if self.token_budget is None:
            return requested_output_tokens
        remaining = (
            self.token_budget
            - self._token_budget_used
            - estimated_input_tokens
        )
        if remaining <= 0:
            raise AITokenBudgetExceededError()
        return min(requested_output_tokens, remaining)

    def _record_usage(self, result: ProviderResult, estimated_input_tokens: int) -> None:
        input_tokens = (
            result.input_tokens
            if result.input_tokens is not None
            else estimated_input_tokens
        )
        output_tokens = (
            result.output_tokens
            if result.output_tokens is not None
            else _estimate_tokens(result.text)
        )
        self.input_tokens_used += input_tokens
        self.output_tokens_used += output_tokens
        if self.token_budget is not None:
            self._token_budget_used += input_tokens + output_tokens

    def usage_result(self) -> ProviderResult:
        return ProviderResult(
            text="",
            provider=self.settings.provider,
            model=self.settings.model,
            input_tokens=self.input_tokens_used,
            output_tokens=self.output_tokens_used,
        )

    async def close(self) -> None:
        await self.provider.close()


def redact_resume_contact_details(text: str) -> str:
    without_emails = EMAIL_PATTERN.sub("[redacted email]", text)
    return NORTH_AMERICAN_PHONE_PATTERN.sub("[redacted phone]", without_emails)


def _estimate_tokens(value: str) -> int:
    return max(1, math.ceil(len(value) / 4))
