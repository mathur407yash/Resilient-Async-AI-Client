import asyncio
import time
import uuid
from typing import Any

import httpx

from app.core.config import Settings
from app.models.request import LLMRequest
from app.models.response import LLMResponse, TokenUsage
from .base_provider import BaseProvider, TextGenerationCapability


class MockLLMProvider(BaseProvider, TextGenerationCapability):
    """Deterministic, offline text generation simulation."""

    def __init__(
        self,
        transport: httpx.MockTransport,
        settings: Settings,
        delay_seconds: float = 0.05,
    ) -> None:
        self._transport = transport
        self.settings = settings
        self.delay_seconds = delay_seconds
        self._client: httpx.AsyncClient | None = None

    @property
    def name(self) -> str:
        return "mock-llm"

    async def start(self) -> None:
        if self._client is None:
            self._client = httpx.AsyncClient(
                transport=self._transport,
                timeout=httpx.Timeout(self.settings.total_timeout),
            )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def generate_response(self, request: LLMRequest) -> LLMResponse:
        if self._client is None:
            await self.start()
        started = time.perf_counter()
        await asyncio.sleep(self.delay_seconds)
        response = await self._client.post(
            "https://mock.local/v1/generate",
            json=request.model_dump(),
        )
        data = response.json()
        elapsed_ms = (time.perf_counter() - started) * 1000
        prompt_tokens = len(request.prompt.split())
        completion_tokens = max(1, len(str(data["content"]).split()))
        usage = TokenUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        )
        return LLMResponse(
            request_id=str(uuid.uuid4()),
            model=request.model,
            content=data["content"],
            usage=usage,
            latency_ms=elapsed_ms,
            simulated=True,
        )
