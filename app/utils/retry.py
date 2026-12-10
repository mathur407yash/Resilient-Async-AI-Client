import asyncio
from datetime import datetime
from email.utils import parsedate_to_datetime
import httpx

from app.core.config import Settings
from app.core.exceptions import (
    AuthenticationError,
    InvalidResponseError,
    PermanentQuotaError,
    RateLimitError,
    RetryExhaustedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)


TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
            if parsed.tzinfo is None:
                return None
            return max(0.0, (parsed - datetime.now(parsed.tzinfo)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def is_transient_exception(exc: BaseException) -> bool:
    if isinstance(exc, (
        asyncio.CancelledError,
        InvalidResponseError,
        AuthenticationError,
        PermanentQuotaError,
    )):
        return False
    if isinstance(exc, httpx.TimeoutException):
        return True
    if isinstance(exc, httpx.NetworkError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in TRANSIENT_STATUSES
    if isinstance(exc, ProviderTimeoutError):
        return True
    if isinstance(exc, ProviderUnavailableError):
        return getattr(exc, "status_code", None) in TRANSIENT_STATUSES or getattr(exc, "status_code", None) is None
    if isinstance(exc, RateLimitError):
        return True
    return isinstance(exc, RetryExhaustedError)
