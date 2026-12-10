from pydantic import ValidationError

import httpx

from app.clients.http_client import ResilientHTTPClient
from app.core.exceptions import InvalidResponseError
from app.models.response import ModelInfo
from .base_provider import BaseProvider, ModelMetadataCapability


class HuggingFaceProvider(BaseProvider, ModelMetadataCapability):
    """Public Hugging Face metadata API provider."""

    def __init__(self, http_client: ResilientHTTPClient) -> None:
        self._http_client = http_client

    @property
    def name(self) -> str:
        return "huggingface"

    async def fetch_model(self, model_id: str) -> ModelInfo:
        if not model_id.strip():
            raise ValueError("model_id must not be blank")
        if "/" in model_id:
            from urllib.parse import quote
            model_path = quote(model_id, safe="/")
        else:
            model_path = model_id
        url = f"/api/models/{model_path}"

        # A relative URL keeps this provider bounded to the configured HTTP base URL.
        response, _ = await self._http_client.get(url)
        try:
            return ModelInfo.model_validate(response.json())
        except (httpx.DecodingError, ValueError, ValidationError) as exc:
            raise InvalidResponseError("Hugging Face metadata has an invalid JSON or schema") from exc
