import os
from dataclasses import dataclass


def _positive_int(name: str, default: int, *, minimum: int = 1) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer of at least {minimum}") from exc
    if value < minimum:
        raise RuntimeError(f"{name} must be an integer of at least {minimum}")
    return value


def _enabled() -> bool:
    value = os.getenv("AGENT_ENABLED", "true").strip().lower()
    if value not in {"true", "false"}:
        raise RuntimeError("AGENT_ENABLED must be either true or false")
    return value == "true"


@dataclass(frozen=True)
class AgentSettings:
    enabled: bool
    max_iterations: int
    max_tool_calls: int
    max_execution_seconds: int
    max_input_length: int
    max_history_messages: int
    max_output_length: int
    max_token_budget: int
    conversation_retention_days: int

    @classmethod
    def from_env(cls) -> "AgentSettings":
        return cls(
            enabled=_enabled(),
            max_iterations=_positive_int("AGENT_MAX_ITERATIONS", 5),
            max_tool_calls=_positive_int("AGENT_MAX_TOOL_CALLS", 8),
            max_execution_seconds=_positive_int("AGENT_MAX_EXECUTION_SECONDS", 30),
            max_input_length=_positive_int("AGENT_MAX_INPUT_LENGTH", 8000),
            max_history_messages=_positive_int(
                "AGENT_MAX_HISTORY_MESSAGES",
                12,
                minimum=2,
            ),
            max_output_length=_positive_int("AGENT_MAX_OUTPUT_LENGTH", 8000),
            max_token_budget=_positive_int("AGENT_MAX_TOKEN_BUDGET", 4000),
            conversation_retention_days=_positive_int(
                "AGENT_CONVERSATION_RETENTION_DAYS",
                30,
            ),
        )
