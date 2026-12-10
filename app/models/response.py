from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator


class ModelInfo(BaseModel):
    id: str
    downloads: int = Field(ge=0)
    likes: int = Field(ge=0)
    pipeline_tag: Optional[str] = None


class TokenUsage(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_total(self) -> "TokenUsage":
        if self.total_tokens != self.prompt_tokens + self.completion_tokens:
            raise ValueError("total_tokens must equal prompt_tokens plus completion_tokens")
        return self


class LLMResponse(BaseModel):
    request_id: str
    model: str
    content: str = Field(min_length=1)
    usage: TokenUsage
    latency_ms: float = Field(ge=0)
    simulated: bool


class OperationResult(BaseModel):
    operation_id: str
    success: bool
    data: Any = None
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    attempts: int = Field(ge=0)
    latency_ms: float = Field(ge=0)
