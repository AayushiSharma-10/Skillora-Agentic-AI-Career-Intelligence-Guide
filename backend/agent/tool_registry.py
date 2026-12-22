import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from ai.providers.base import ProviderResult
from ai.services.ai_service import AIService
from models import User


@dataclass(frozen=True)
class ToolExecutionContext:
    db: Session
    student: User
    ai_service: AIService
    selected_resume_id: int | None
    selected_job_id: int | None
    max_output_length: int


@dataclass(frozen=True)
class ToolExecutionResult:
    data: dict[str, Any]
    summary: str
    provider_result: ProviderResult | None = None


class ToolExecutionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.public_message = message


ToolHandler = Callable[
    [ToolExecutionContext, BaseModel],
    Awaitable[ToolExecutionResult],
]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    arguments_model: type[BaseModel]
    handler: ToolHandler


class ToolRegistry:
    def __init__(self, specs: list[ToolSpec]):
        names = [spec.name for spec in specs]
        if len(names) != len(set(names)):
            raise ValueError("Tool names must be unique")
        self._specs = {spec.name: spec for spec in specs}

    @property
    def names(self) -> list[str]:
        return list(self._specs)

    def catalog(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.arguments_model.model_json_schema(),
                "strict": True,
            }
            for spec in self._specs.values()
        ]

    async def execute(
        self,
        name: str,
        arguments: str,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        spec = self._specs.get(name)
        if spec is None:
            raise ToolExecutionError("unknown_tool", "This tool is not available.")
        try:
            parsed_arguments = spec.arguments_model.model_validate_json(arguments)
        except (ValidationError, ValueError) as exc:
            raise ToolExecutionError(
                "invalid_tool_arguments",
                "The tool arguments were invalid.",
            ) from exc
        return await spec.handler(context, parsed_arguments)

    @staticmethod
    def serialize_result(result: ToolExecutionResult, max_length: int) -> str:
        try:
            serialized = json.dumps(
                {"ok": True, "data": result.data},
                ensure_ascii=True,
                allow_nan=False,
                separators=(",", ":"),
            )
        except (TypeError, ValueError) as exc:
            raise ToolExecutionError(
                "invalid_tool_result",
                "The tool could not return a valid result.",
            ) from exc
        if len(serialized) > max_length:
            raise ToolExecutionError(
                "tool_result_too_large",
                "The tool result exceeded the allowed size.",
            )
        return serialized
