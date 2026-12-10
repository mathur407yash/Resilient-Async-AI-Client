from abc import ABC, abstractmethod
from typing import Sequence

from app.models.request import LLMRequest
from app.models.response import LLMResponse, ModelInfo


class BaseProvider(ABC):
    """Common provider lifecycle contract."""

    @property
    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def __aenter__(self) -> "BaseProvider":
        await self.start()
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        await self.close()


class ModelMetadataCapability(ABC):
    @abstractmethod
    async def fetch_model(self, model_id: str) -> ModelInfo:
        raise NotImplementedError


class TextGenerationCapability(ABC):
    @abstractmethod
    async def generate_response(self, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError
