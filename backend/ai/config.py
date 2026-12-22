import os
from dataclasses import dataclass


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a positive integer") from exc
    if value <= 0:
        raise RuntimeError(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class AISettings:
    provider: str
    api_key: str | None
    model: str
    timeout_seconds: float
    max_input_length: int
    max_output_tokens: int
    requests_per_hour: int

    @classmethod
    def from_env(cls) -> "AISettings":
        provider = os.getenv("AI_PROVIDER", "openai").strip().lower()
        if provider != "openai":
            raise RuntimeError(f"Unsupported AI_PROVIDER: {provider}")

        model = os.getenv("AI_MODEL", "gpt-6-luna").strip()
        if not model:
            raise RuntimeError("AI_MODEL must not be empty")

        try:
            timeout_seconds = float(os.getenv("AI_TIMEOUT", "30"))
        except ValueError as exc:
            raise RuntimeError("AI_TIMEOUT must be a positive number") from exc
        if timeout_seconds <= 0:
            raise RuntimeError("AI_TIMEOUT must be a positive number")

        api_key = os.getenv("OPENAI_API_KEY", "").strip() or None
        return cls(
            provider=provider,
            api_key=api_key,
            model=model,
            timeout_seconds=timeout_seconds,
            max_input_length=_positive_int("AI_MAX_INPUT_LENGTH", 20000),
            max_output_tokens=_positive_int("AI_MAX_OUTPUT_TOKENS", 1400),
            requests_per_hour=_positive_int("AI_REQUESTS_PER_HOUR", 10),
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.model)
