import asyncio
import logging
import random
import time
import uuid
from typing import Any, Mapping

import httpx
from pydantic import ValidationError
from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt

from app.core.config import Settings
from app.core.exceptions import (
    AuthenticationError,
    InvalidResponseError,
    PermanentQuotaError,
    ProviderUnavailableError,
    ProviderTimeoutError,
    RateLimitError,
    RetryExhaustedError,
)
from app.utils.retry import is_transient_exception, parse_retry_after


class ResilientHTTPClient:
    """Reusable HTTP transport with pooling, concurrency control, and bounded retries."""

    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient,
        logger: logging.Logger,
    ) -> None:
        self.settings = settings
        self._client = client
        self._logger = logger
        self._semaphore = asyncio.Semaphore(settings.max_concurrency)
        self.http_attempts = 0
        self.retries = 0

    async def __aenter__(self) -> "ResilientHTTPClient":
        if self._client.is_closed:
            await self._client.__aenter__()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        await self._client.__aexit__(exc_type, exc, traceback)

    def _timeout(self) -> httpx.Timeout:
        return httpx.Timeout(
            timeout=self.settings.total_timeout,
            connect=self.settings.connect_timeout,
            read=self.settings.read_timeout,
            write=self.settings.write_timeout,
            pool=self.settings.pool_timeout,
        )

    def _wait(self, state: Any) -> float:
        exception = state.outcome.exception() if state.outcome else None
        retry_after = None
        if isinstance(exception, httpx.HTTPStatusError):
            retry_after = parse_retry_after(exception.response.headers.get("retry-after"))
        elif isinstance(exception, RateLimitError):
            retry_after = parse_retry_after(exception.retry_after)
        elif isinstance(exception, ProviderUnavailableError):
            retry_after = parse_retry_after(exception.retry_after)

        exponential = min(
            self.settings.backoff_max,
            self.settings.backoff_base * (2 ** max(0, state.attempt_number - 1)),
        )
        jitter = random.uniform(0, 0.25)
        delay = max(retry_after or 0.0, exponential + jitter)
        return max(0.0, delay)

    def _map_http_error(self, response: httpx.Response) -> Exception:
        status = response.status_code
        if status == 401:
            return AuthenticationError("Authentication was rejected", status)
        if status == 403:
            return AuthenticationError("Access is forbidden", status)
        if status == 429:
            if response.headers.get("x-quota-exhausted") == "true":
                return PermanentQuotaError("Permanent quota exhausted", status)
            error = RateLimitError("Rate limit exceeded", status)
            error.retry_after = response.headers.get("retry-after")
            return error
        if status in {408, 500, 502, 503, 504}:
            return httpx.HTTPStatusError(
                f"HTTP {status}",
                request=response.request,
                response=response,
            )
        return ProviderUnavailableError(f"Provider returned HTTP {status}", status)

    async def request(
        self,
        method: str,
        url: str,
        *,
        operation_id: str | None = None,
        allow_post_retry: bool = False,
        **kwargs: Any,
    ) -> tuple[httpx.Response, int]:
        op_id = operation_id or str(uuid.uuid4())
        attempts = 0

        async def send_once() -> httpx.Response:
            nonlocal attempts
            attempts += 1
            self.http_attempts += 1
            async with self._semaphore:
                self._logger.info(
                    "operation=%s attempt=%s http_method=%s",
                    op_id,
                    attempts,
                    method,
                )
                response = await self._client.request(method, url, **kwargs)
                if response.is_error:
                    error = self._map_http_error(response)
                    raise error
                return response

        retry_method = retry_if_exception(is_transient_exception)
        if method.upper() == "POST" and not allow_post_retry:
            retry_method = retry_if_exception(lambda exc: False)

        try:
            async with asyncio.timeout(self.settings.total_timeout):
                deadline = time.monotonic() + self.settings.total_timeout

                def wait_before_retry(state: Any) -> float:
                    if state.attempt_number >= self.settings.max_attempts:
                        return 0.0
                    delay = self._wait(state)
                    remaining = deadline - time.monotonic()
                    if delay > remaining:
                        raise ProviderTimeoutError(
                            "Retry-After delay exceeds the remaining operation deadline"
                        )
                    self.retries += 1
                    self._logger.info(
                        "operation=%s retry_delay=%.3f",
                        op_id,
                        delay,
                    )
                    return delay

                async for attempt in AsyncRetrying(
                    retry=retry_method,
                    stop=stop_after_attempt(self.settings.max_attempts),
                    wait=wait_before_retry,
                    reraise=True,
                ):
                    with attempt:
                        try:
                            response = await send_once()
                        except httpx.TimeoutException as exc:
                            raise ProviderTimeoutError("Provider request timed out") from exc
                        except httpx.NetworkError as exc:
                            raise ProviderUnavailableError("Provider connection failed") from exc
                        except httpx.HTTPStatusError as exc:
                            raise ProviderUnavailableError(
                                f"Provider returned HTTP {exc.response.status_code}",
                                exc.response.status_code,
                                exc.response.headers.get("retry-after"),
                            ) from exc
                        except Exception:
                            raise
                        self._logger.info(
                            "operation=%s status=%s",
                            op_id,
                            response.status_code,
                        )
                        return response, attempts
        except asyncio.TimeoutError as exc:
            raise ProviderTimeoutError("Overall operation deadline exceeded") from exc
        except RetryExhaustedError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Provider request timed out") from exc
        except httpx.NetworkError as exc:
            raise ProviderUnavailableError("Provider connection failed") from exc
        except httpx.HTTPStatusError as exc:
            raise ProviderUnavailableError(
                f"Provider returned HTTP {exc.response.status_code}",
                exc.response.status_code,
                exc.response.headers.get("retry-after"),
            ) from exc

        raise RetryExhaustedError("Retry attempts exhausted")

    async def get(self, url: str, *, operation_id: str | None = None, **kwargs: Any) -> tuple[httpx.Response, int]:
        return await self.request("GET", url, operation_id=operation_id, **kwargs)

    async def post(
        self,
        url: str,
        *,
        operation_id: str | None = None,
        allow_post_retry: bool = False,
        **kwargs: Any,
    ) -> tuple[httpx.Response, int]:
        return await self.request(
            "POST",
            url,
            operation_id=operation_id,
            allow_post_retry=allow_post_retry,
            **kwargs,
        )
