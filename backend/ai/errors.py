class AIServiceError(Exception):
    code = "ai_service_error"
    public_message = "AI service could not complete this request."
    status_code = 502

    def __init__(self, retry_after: int | None = None):
        super().__init__(self.public_message)
        self.retry_after = retry_after


class AIConfigurationError(AIServiceError):
    code = "ai_not_configured"
    public_message = "AI features are not configured."
    status_code = 503


class AIProviderAuthenticationError(AIServiceError):
    code = "ai_provider_authentication_failed"
    public_message = "AI provider credentials were rejected."
    status_code = 503


class AIProviderRateLimitError(AIServiceError):
    code = "ai_provider_rate_limited"
    public_message = "The AI provider is temporarily rate limiting requests."
    status_code = 429


class AIProviderTimeoutError(AIServiceError):
    code = "ai_provider_timeout"
    public_message = "The AI provider did not respond in time."
    status_code = 504


class AIProviderUnavailableError(AIServiceError):
    code = "ai_provider_unavailable"
    public_message = "The AI provider is temporarily unavailable."
    status_code = 503


class AIProviderRefusalError(AIServiceError):
    code = "ai_provider_refused"
    public_message = "The AI provider could not fulfill this request."
    status_code = 422


class AIInvalidResponseError(AIServiceError):
    code = "ai_invalid_response"
    public_message = "The AI provider returned an invalid response."
    status_code = 502


class AIInputTooLongError(AIServiceError):
    code = "ai_input_too_long"
    public_message = "The selected information exceeds the AI input limit."
    status_code = 413


class AITokenBudgetExceededError(AIServiceError):
    code = "agent_token_budget_reached"
    public_message = "The configured career-agent token budget was reached."
    status_code = 429


class AIUsageLimitError(AIServiceError):
    code = "ai_usage_limit"
    public_message = "The AI request limit has been reached. Try again later."
    status_code = 429
