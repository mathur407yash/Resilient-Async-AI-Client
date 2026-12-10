from pydantic import BaseModel, Field, field_validator


class LLMRequest(BaseModel):
    model: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_tokens: int = Field(default=128, gt=0)

    @field_validator("model", "prompt")
    @classmethod
    def reject_blank_strings(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be blank")
        return value
