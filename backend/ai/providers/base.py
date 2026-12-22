from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable


@dataclass(frozen=True)
class ProviderResult:
    text: str
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class ProviderToolCall:
    call_id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class AgentProviderTurn:
    text: str | None
    tool_calls: list[ProviderToolCall]
    output_items: list[dict[str, Any]]
    usage: ProviderResult


class LLMProvider(Protocol):
    provider_name: str
    model: str

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_name: str,
        response_schema: dict,
        max_output_tokens: int | None = None,
    ) -> ProviderResult: ...

    async def close(self) -> None: ...


@runtime_checkable
class ToolCallingLLMProvider(LLMProvider, Protocol):
    async def generate_tool_turn(
        self,
        *,
        system_prompt: str,
        input_items: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_output_tokens: int,
        tool_choice: Literal["auto", "none"] = "auto",
    ) -> AgentProviderTurn: ...
