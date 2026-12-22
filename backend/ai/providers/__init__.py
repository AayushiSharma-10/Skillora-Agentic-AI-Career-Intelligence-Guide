from ai.config import AISettings
from ai.errors import AIConfigurationError
from ai.providers.base import LLMProvider
from ai.providers.openai_provider import OpenAIProvider


def create_provider(settings: AISettings) -> LLMProvider:
    if settings.provider == "openai":
        return OpenAIProvider(settings)
    raise AIConfigurationError()
