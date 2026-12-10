import asyncio
import logging
import time
import uuid
from typing import Any, Sequence

from app.core.exceptions import AIClientError
from app.models.request import LLMRequest
from app.models.response import OperationResult
from app.providers.base_provider import (
    ModelMetadataCapability,
    TextGenerationCapability,
)


class AIService:
    """Business service separating orchestration from HTTP transport."""

    def __init__(
        self,
        metadata_provider: ModelMetadataCapability,
        generation_provider: TextGenerationCapability,
        logger: logging.Logger,
        http_attempt_tracker: Any | None = None,
    ) -> None:
        self.metadata_provider = metadata_provider
        self.generation_provider = generation_provider
        self.logger = logger
        self.http_attempt_tracker = http_attempt_tracker
        self.total_logical_operations = 0
        self.successful_operations = 0
        self.failed_operations = 0
        self.retries = 0
        self._latencies: list[float] = []

    async def fetch_model(self, model_id: str) -> OperationResult:
        return await self._run_operation(
            "fetch_model",
            lambda: self.metadata_provider.fetch_model(model_id),
            data_name="model",
        )

    async def fetch_models(self, model_ids: Sequence[str]) -> list[OperationResult]:
        return await asyncio.gather(
            *(self.fetch_model(model_id) for model_id in model_ids)
        )

    async def generate_response(self, request: LLMRequest) -> OperationResult:
        return await self._run_operation(
            "generate_response",
            lambda: self.generation_provider.generate_response(request),
            data_name="response",
        )

    async def generate_multiple_responses(
        self, requests: Sequence[LLMRequest]
    ) -> list[OperationResult]:
        return await asyncio.gather(
            *(self.generate_response(request) for request in requests)
        )

    async def _run_operation(
        self,
        operation_name: str,
        action: Any,
        *,
        data_name: str,
    ) -> OperationResult:
        operation_id = str(uuid.uuid4())
        started = time.perf_counter()
        self.total_logical_operations += 1
        self.logger.info(
            "operation=%s operation_name=%s start",
            operation_id,
            operation_name,
        )
        attempts = 1
        try:
            data = await action()
            elapsed_ms = (time.perf_counter() - started) * 1000
            self.successful_operations += 1
            self._latencies.append(elapsed_ms)
            self.logger.info(
                "operation=%s completion success latency_ms=%.2f",
                operation_id,
                elapsed_ms,
            )
            return OperationResult(
                operation_id=operation_id,
                success=True,
                data=data,
                attempts=attempts,
                latency_ms=elapsed_ms,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            self.failed_operations += 1
            self._latencies.append(elapsed_ms)
            error_type = type(exc).__name__
            message = str(exc) or "Operation failed"
            self.logger.error(
                "operation=%s completion failed error_type=%s latency_ms=%.2f",
                operation_id,
                error_type,
                elapsed_ms,
            )
            return OperationResult(
                operation_id=operation_id,
                success=False,
                error_type=error_type,
                error_message=message,
                attempts=attempts,
                latency_ms=elapsed_ms,
            )

    def statistics(self) -> dict[str, int | float]:
        average = sum(self._latencies) / len(self._latencies) if self._latencies else 0.0
        http_attempts = getattr(self.http_attempt_tracker, "http_attempts", 0)
        retries = getattr(self.http_attempt_tracker, "retries", 0)
        return {
            "total_logical_operations": self.total_logical_operations,
            "total_http_attempts": http_attempts,
            "successful_operations": self.successful_operations,
            "failed_operations": self.failed_operations,
            "retries": retries,
            "average_operation_latency_ms": average,
        }
