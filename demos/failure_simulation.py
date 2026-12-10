import time

import httpx
import asyncio

from app.clients.http_client import ResilientHTTPClient
from app.core.config import Settings
from app.core.exceptions import (
    AuthenticationError,
    InvalidResponseError,
    PermanentQuotaError,
    ProviderTimeoutError,
)
from app.core.logging_config import configure_logging
from app.providers.huggingface_provider import HuggingFaceProvider
from app.providers.mock_llm_provider import MockLLMProvider
from app.services.ai_service import AIService


async def run_success_scenario() -> None:
    settings = Settings()
    logger = configure_logging(settings)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"status": "ok", "scenario": "http_200"},
            request=request,
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        response, attempts = await resilient_client.get(
            "https://offline.local/success",
            operation_id="offline-http-200",
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "scenario": "http_200"}
    assert attempts == 1
    print("HTTP 200 scenario passed: status=200, attempts=1")


async def run_503_recovery_scenario() -> None:
    settings = Settings(
        max_attempts=3,
        backoff_base=0.01,
        backoff_max=0.02,
    )
    logger = configure_logging(settings)
    attempt_count = 0
    expected_payload = {"status": "ok", "scenario": "http_503_recovery"}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        if attempt_count < 3:
            return httpx.Response(
                503,
                json={"detail": "service unavailable"},
                request=request,
            )
        return httpx.Response(
            200,
            json=expected_payload,
            request=request,
        )

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        response, returned_attempts = await resilient_client.get(
            "https://offline.local/recover",
            operation_id="offline-http-503-recovery",
        )
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert attempt_count == 3
    assert returned_attempts == 3
    assert resilient_client.retries == 2
    assert response.status_code == 200
    assert response.json() == expected_payload
    print(
        "HTTP 503 recovery scenario passed: "
        f"attempts={attempt_count}, retries={resilient_client.retries}, "
        f"status={response.status_code}, elapsed_ms={elapsed_ms:.2f}"
    )


async def run_429_retry_after_scenario() -> None:
    settings = Settings(
        max_attempts=2,
        backoff_base=0.01,
        backoff_max=0.02,
        total_timeout=5,
    )
    logger = configure_logging(settings)
    attempt_count = 0
    attempt_times: list[float] = []
    expected_payload = {"status": "ok", "scenario": "http_429_retry_after"}
    retry_after_value = "1"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        attempt_times.append(time.perf_counter())
        if attempt_count == 1:
            return httpx.Response(
                429,
                json={"detail": "too many requests"},
                headers={"Retry-After": retry_after_value},
                request=request,
            )
        return httpx.Response(
            200,
            json=expected_payload,
            request=request,
        )

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        response, returned_attempts = await resilient_client.get(
            "https://offline.local/rate-limited",
            operation_id="offline-http-429-retry-after",
        )
    elapsed_ms = (time.perf_counter() - started) * 1000
    waiting_seconds = attempt_times[1] - attempt_times[0]

    assert attempt_count == 2
    assert returned_attempts == 2
    assert resilient_client.retries == 1
    assert waiting_seconds >= 1.0 - 0.05
    assert response.status_code == 200
    assert response.json() == expected_payload
    print(
        "HTTP 429 Retry-After scenario passed: "
        f"attempts={attempt_count}, retries={resilient_client.retries}, "
        f"retry_after={retry_after_value}, waiting_s={waiting_seconds:.3f}, "
        f"status={response.status_code}, elapsed_ms={elapsed_ms:.2f}"
    )


async def run_401_scenario() -> None:
    settings = Settings(max_attempts=3)
    logger = configure_logging(settings)
    attempt_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        return httpx.Response(
            401,
            json={"detail": "invalid authentication"},
            request=request,
        )

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    caught: AuthenticationError | None = None
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        try:
            await resilient_client.get(
                "https://offline.local/unauthorized",
                operation_id="offline-http-401",
            )
        except AuthenticationError as exc:
            caught = exc
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert attempt_count == 1
    assert resilient_client.retries == 0
    assert caught is not None
    assert caught.status_code == 401
    assert "invalid authentication" not in str(caught)
    print(
        "HTTP 401 scenario passed: "
        f"attempts={attempt_count}, retries={resilient_client.retries}, "
        f"exception={type(caught).__name__}, status=401, "
        f"elapsed_ms={elapsed_ms:.2f}"
    )


async def run_read_timeout_scenario() -> None:
    settings = Settings(
        max_attempts=3,
        backoff_base=0.01,
        backoff_max=0.02,
        total_timeout=5,
    )
    logger = configure_logging(settings)
    attempt_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        raise httpx.ReadTimeout("offline read timeout", request=request)

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    caught: ProviderTimeoutError | None = None
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        try:
            await resilient_client.get(
                "https://offline.local/read-timeout",
                operation_id="offline-read-timeout",
            )
        except ProviderTimeoutError as exc:
            caught = exc
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert attempt_count == 3
    assert resilient_client.retries == 2
    assert caught is not None
    assert isinstance(caught.__cause__, httpx.ReadTimeout)
    print(
        "Repeated read timeout scenario passed: "
        f"attempts={attempt_count}, retries={resilient_client.retries}, "
        f"exception={type(caught).__name__}, "
        f"cause={type(caught.__cause__).__name__ if caught.__cause__ else 'none'}, "
        f"elapsed_ms={elapsed_ms:.2f}"
    )


async def run_malformed_json_scenario() -> None:
    settings = Settings(max_attempts=3)
    logger = configure_logging(settings)
    attempt_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        return httpx.Response(
            200,
            content=b'{"id":',
            headers={"content-type": "application/json"},
            request=request,
        )

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    caught: InvalidResponseError | None = None
    async with httpx.AsyncClient(
        transport=transport,
        base_url=settings.hf_base_url,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        provider = HuggingFaceProvider(resilient_client)
        try:
            await provider.fetch_model("offline/malformed")
        except InvalidResponseError as exc:
            caught = exc
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert attempt_count == 1
    assert resilient_client.retries == 0
    assert caught is not None
    assert caught.__cause__ is not None
    print(
        "Malformed JSON scenario passed: "
        f"attempts={attempt_count}, retries={resilient_client.retries}, "
        f"exception={type(caught).__name__}, "
        f"cause={type(caught.__cause__).__name__}, "
        f"elapsed_ms={elapsed_ms:.2f}"
    )


async def run_invalid_schema_scenario() -> None:
    settings = Settings(max_attempts=3)
    logger = configure_logging(settings)
    attempt_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        return httpx.Response(
            200,
            json={"id": "offline/invalid", "downloads": -1, "likes": 0},
            request=request,
        )

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    caught: InvalidResponseError | None = None
    async with httpx.AsyncClient(
        transport=transport,
        base_url=settings.hf_base_url,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        provider = HuggingFaceProvider(resilient_client)
        try:
            await provider.fetch_model("offline/invalid")
        except InvalidResponseError as exc:
            caught = exc
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert attempt_count == 1
    assert resilient_client.retries == 0
    assert caught is not None
    assert caught.__cause__.__class__.__name__ == "ValidationError"
    print(
        "Invalid schema scenario passed: "
        f"attempts={attempt_count}, retries={resilient_client.retries}, "
        f"exception={type(caught).__name__}, "
        f"cause={type(caught.__cause__).__name__}, "
        f"elapsed_ms={elapsed_ms:.2f}"
    )


async def run_permanent_quota_scenario() -> None:
    settings = Settings(max_attempts=3)
    logger = configure_logging(settings)
    attempt_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        return httpx.Response(
            429,
            json={"detail": "quota exhausted"},
            headers={"x-quota-exhausted": "true"},
            request=request,
        )

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    caught: PermanentQuotaError | None = None
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        try:
            await resilient_client.get(
                "https://offline.local/permanent-quota",
                operation_id="offline-permanent-quota",
            )
        except PermanentQuotaError as exc:
            caught = exc
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert attempt_count == 1
    assert resilient_client.retries == 0
    assert caught is not None
    assert caught.status_code == 429
    print(
        "Permanent quota scenario passed: "
        f"attempts={attempt_count}, retries={resilient_client.retries}, "
        f"exception={type(caught).__name__}, status={caught.status_code}, "
        f"elapsed_ms={elapsed_ms:.2f}"
    )


async def run_deadline_scenario() -> None:
    settings = Settings(
        max_attempts=3,
        backoff_base=0.01,
        backoff_max=0.02,
        total_timeout=0.15,
    )
    logger = configure_logging(settings)
    attempt_count = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        attempt_count += 1
        await asyncio.sleep(1)
        return httpx.Response(200, json={"status": "ok"}, request=request)

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    caught: ProviderTimeoutError | None = None
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        try:
            await resilient_client.get(
                "https://offline.local/deadline",
                operation_id="offline-deadline",
            )
        except ProviderTimeoutError as exc:
            caught = exc
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert attempt_count == 1
    assert resilient_client.retries == 0
    assert caught is not None
    assert 0.10 <= elapsed_ms / 1000 <= 0.50
    assert resilient_client._semaphore._value == settings.max_concurrency
    print(
        "Operation deadline scenario passed: "
        f"attempts={attempt_count}, retries={resilient_client.retries}, "
        f"exception={type(caught).__name__}, "
        f"elapsed_s={elapsed_ms / 1000:.3f}"
    )


async def run_concurrent_partial_failures_scenario() -> None:
    settings = Settings(
        max_attempts=3,
        max_concurrency=2,
        backoff_base=0.01,
        backoff_max=0.02,
        total_timeout=5,
    )
    logger = configure_logging(settings)
    attempt_counts = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0}
    active = 0
    peak_active = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, peak_active
        active += 1
        peak_active = max(peak_active, active)
        await asyncio.sleep(0.02)
        try:
            path = request.url.path
            model = path.rsplit("/", 1)[-1]
            attempt_counts[model] += 1
            if model == "B":
                return httpx.Response(401, json={"detail": "unauthorized"}, request=request)
            if model == "C":
                if attempt_counts["C"] == 1:
                    return httpx.Response(503, json={"detail": "retry"}, request=request)
                return httpx.Response(
                    200,
                    json={"id": "C", "downloads": 3, "likes": 1},
                    request=request,
                )
            if model == "D":
                return httpx.Response(
                    200,
                    json={"id": "D", "downloads": -1, "likes": 0},
                    request=request,
                )
            return httpx.Response(
                200,
                json={"id": model, "downloads": 1, "likes": 0},
                request=request,
            )
        finally:
            active -= 1

    transport = httpx.MockTransport(handler)
    started = time.perf_counter()
    async with httpx.AsyncClient(
        transport=transport,
        base_url=settings.hf_base_url,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)
        metadata_provider = HuggingFaceProvider(resilient_client)
        mock_provider = MockLLMProvider(
            httpx.MockTransport(lambda request: httpx.Response(200, json={"content": "unused"}, request=request)),
            settings,
        )
        service = AIService(metadata_provider, mock_provider, logger, resilient_client)
        async with mock_provider:
            results = await service.fetch_models(["A", "B", "C", "D", "E"])
    elapsed_ms = (time.perf_counter() - started) * 1000

    assert [result.data.id if result.success else None for result in results] == ["A", None, "C", None, "E"]
    assert results[1].error_type == "AuthenticationError"
    assert results[3].error_type == "InvalidResponseError"
    assert sum(attempt_counts.values()) == 6
    assert attempt_counts["C"] == 2
    assert attempt_counts["B"] == 1
    assert attempt_counts["D"] == 1
    assert resilient_client.retries == 1
    assert 1 <= peak_active <= settings.max_concurrency
    assert resilient_client._semaphore._value == settings.max_concurrency
    print(
        "Concurrent partial failures scenario passed: "
        f"attempts={sum(attempt_counts.values())}, "
        f"retries={resilient_client.retries}, "
        f"peak_concurrency={peak_active}, elapsed_ms={elapsed_ms:.2f}"
    )


async def run_all_simulations() -> None:
    await run_success_scenario()
    await run_503_recovery_scenario()
    await run_429_retry_after_scenario()
    await run_401_scenario()
    await run_read_timeout_scenario()
    await run_malformed_json_scenario()
    await run_invalid_schema_scenario()
    await run_permanent_quota_scenario()
    await run_deadline_scenario()
    await run_concurrent_partial_failures_scenario()


async def run_benchmark() -> None:
    settings = Settings(
        max_attempts=1,
        max_concurrency=3,
        total_timeout=5,
    )
    logger = configure_logging(settings)
    request_count = 12
    active = 0
    peak_active = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, peak_active
        active += 1
        peak_active = max(peak_active, active)
        await asyncio.sleep(0.05)
        try:
            index = int(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(
                200,
                json={"status": "ok", "index": index},
                request=request,
            )
        finally:
            active -= 1

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(settings.total_timeout),
    ) as http_client:
        resilient_client = ResilientHTTPClient(settings, http_client, logger)

        sequential_started = time.perf_counter()
        sequential_results = []
        for index in range(request_count):
            response, _ = await resilient_client.get(
                f"https://offline.local/benchmark/{index}",
                operation_id=f"benchmark-sequential-{index}",
            )
            sequential_results.append(response.json())
        sequential_ms = (time.perf_counter() - sequential_started) * 1000
        sequential_peak = peak_active

        peak_active = 0
        concurrent_started = time.perf_counter()
        concurrent_responses = await asyncio.gather(*(
            resilient_client.get(
                f"https://offline.local/benchmark/{index}",
                operation_id=f"benchmark-concurrent-{index}",
            )
            for index in range(request_count)
        ))
        concurrent_ms = (time.perf_counter() - concurrent_started) * 1000
        concurrent_results = [response.json() for response, _ in concurrent_responses]

    assert sequential_results == concurrent_results
    assert sequential_peak <= settings.max_concurrency
    assert peak_active <= settings.max_concurrency
    assert peak_active >= 2
    assert all(item["status"] == "ok" for item in concurrent_results)

    speedup = sequential_ms / concurrent_ms
    percentage_saved = ((sequential_ms - concurrent_ms) / sequential_ms) * 100
    print(
        "Simulated asynchronous benchmark: "
        f"requests={request_count}, "
        f"sequential_ms={sequential_ms:.2f}, "
        f"concurrent_ms={concurrent_ms:.2f}, "
        f"speedup={speedup:.2f}x, "
        f"percentage_saved={percentage_saved:.2f}%, "
        f"successful={len(concurrent_results)}, "
        f"peak_concurrency={peak_active}"
    )


if __name__ == "__main__":
    asyncio.run(run_all_simulations())