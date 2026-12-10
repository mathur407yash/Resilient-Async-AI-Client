# Resilient Asynchronous AI API Client

This Python project demonstrates a resilient async HTTP client for public Hugging Face metadata and an offline simulated text response. It uses a shared HTTPX client, bounded concurrency, retry policies, Pydantic models, and structured logging.

## Problem statement

AI API integrations need bounded latency, controlled concurrency, useful retry behavior, and graceful partial failures. This project provides a small, verifiable implementation that separates transport resilience, provider logic, and application orchestration while keeping external API access optional.

## Key features

- Async HTTP requests with shared connection pooling
- Semaphore-based concurrency limits
- Exponential backoff with jitter
- `Retry-After` support for numeric and HTTP-date values
- Transient and permanent error classification
- Pydantic response validation
- Offline MockTransport failure scenarios
- Sequential/concurrent simulated benchmark
- Interactive CLI

## Technology stack

- Python 3.11
- HTTPX
- Pydantic and Pydantic Settings
- Tenacity
- asyncio

## Project structure

```text
resilient-ai-client/
├── app/
│   ├── main.py
│   ├── clients/http_client.py
│   ├── core/
│   ├── models/
│   ├── providers/
│   ├── services/
│   └── utils/retry.py
├── demos/
│   ├── __init__.py
│   └── failure_simulation.py
├── .env.example
├── requirements.txt
├── PROGRESS.md
└── README.md
```

## Architecture

```mermaid
flowchart LR
    CLI[CLI Menu] --> Service[AIService]
    Service --> Metadata[HuggingFaceProvider]
    Service --> Mock[MockLLMProvider]
    Metadata --> HTTP[ResilientHTTPClient]
    HTTP --> Pool[HTTPX AsyncClient]
    HTTP --> Retry[Tenacity Retry Policy]
    HTTP --> API[Hugging Face Public API]
    Mock --> Transport[HTTPX MockTransport]
```

`AIService` coordinates providers and converts exceptions into ordered `OperationResult` values. `ResilientHTTPClient` owns transport retries, deadline enforcement, semaphore control, attempt logging, and retry state.

## Windows setup

```powershell
cd E:\ai-engineer-course\day03\resilient-ai-client
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Run the CLI:

```powershell
.\.venv\Scripts\python.exe -m app.main
```

## Configuration

The `.env.example` file contains the supported settings. `.env` is excluded from Git. Key groups are HTTP timeout values, connection and concurrency limits, retry limits, backoff settings, Hugging Face base URL, and logging level.

## Offline verification

Run all ten scenarios:

```powershell
.\.venv\Scripts\python.exe -c "import asyncio; from demos.failure_simulation import run_all_simulations; asyncio.run(run_all_simulations())"
```

Run the benchmark:

```powershell
.\.venv\Scripts\python.exe -c "import asyncio; from demos.failure_simulation import run_benchmark; asyncio.run(run_benchmark())"
```

The scenarios and benchmark use HTTPX MockTransport and do not call external APIs or require API keys.

## Verified offline results

| Scenario | Attempts | Retries | Duration | Result |
|---|---:|---:|---:|---|
| HTTP 200 | 1 | 0 | measured | PASS |
| HTTP 503 recovery | 3 | 2 | ~0.23–0.46 s | PASS |
| HTTP 429 Retry-After | 2 | 1 | ~1.01 s | PASS |
| HTTP 401 | 1 | 0 | ~1 ms | PASS |
| Repeated ReadTimeout | 3 | 2 | ~0.27–0.43 s | PASS |
| Malformed JSON | 1 | 0 | ~2 ms | PASS |
| Invalid Pydantic schema | 1 | 0 | ~1–25 ms | PASS |
| Permanent quota 429 | 1 | 0 | ~1 ms | PASS |
| Operation deadline | 1 | 0 | ~0.138 s | PASS |
| Concurrent partial failures | 6 | 1 | ~310 ms | PASS |

## Verified benchmark

- Requests: 12
- Sequential: 757.35 ms
- Concurrent: 257.35 ms
- Speedup: 2.94x
- Time saved: 66.02%
- Successful requests: 12
- Actual peak concurrency: 3

These values describe simulated asynchronous delays in MockTransport. They do not measure real network latency, TLS, or connection pooling.

## Error handling

Authentication and permanent quota failures are non-retryable. 503, 429, timeout, and network failures use the configured retry policy unless POST retry protection applies. Response JSON and Pydantic failures are translated to `InvalidResponseError`.

## Security

No API keys or secrets are required for the offline scenarios. `.env` is ignored, and logging does not print provider response payloads.

## Limitations

- Mock LLM responses are deterministic simulations, not AI inference.
- Public Hugging Face metadata calls require internet access.
- The benchmark is an in-process async simulation.
- POST requests are not retried unless explicitly allowed.

## Future enhancements

- Add provider-specific authentication configuration
- Add structured metrics export
- Add automated test coverage and CI workflows
- Add configurable circuit breakers
- Add authenticated inference provider integrations
