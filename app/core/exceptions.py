class AIClientError(Exception):
    """Base exception for client operations."""


class ConfigurationError(AIClientError):
    pass


class AuthenticationError(AIClientError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class PermanentQuotaError(AIClientError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RateLimitError(AIClientError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after: str | None = None


class ProviderUnavailableError(AIClientError):
    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        retry_after: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class ProviderTimeoutError(AIClientError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ConnectionPoolError(AIClientError):
    pass


class InvalidResponseError(AIClientError):
    pass


class RetryExhaustedError(AIClientError):
    pass
