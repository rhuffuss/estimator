"""Request/response contracts of the estimation API."""

from pydantic import BaseModel, ConfigDict, Field

from app.config import Provider

MIN_TRANSCRIPTION_CHARS = 50
# ~25k tokens: fits comfortably in the context window of the default models and caps cost.
MAX_TRANSCRIPTION_CHARS = 100_000


class EstimationRequest(BaseModel):
    """A meeting transcription to estimate."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "transcription": (
                        "Reunión con el cliente: necesitan una web para reservar clases en su "
                        "estudio de yoga, con pagos online y un panel para los profesores..."
                    )
                }
            ]
        },
    )

    transcription: str = Field(
        ...,
        min_length=MIN_TRANSCRIPTION_CHARS,
        max_length=MAX_TRANSCRIPTION_CHARS,
        description="Plain-text transcription of the meeting with the client.",
    )


class TokenUsage(BaseModel):
    """Token consumption reported by the provider."""

    input_tokens: int = Field(..., ge=0)
    output_tokens: int = Field(..., ge=0)
    total_tokens: int = Field(..., ge=0)


class EstimationResponse(BaseModel):
    """The generated estimation plus the metadata needed to trace and cost the call."""

    estimation: str = Field(..., description="Estimation in Markdown.")
    model: str = Field(..., description="Model that produced the estimation.")
    provider: Provider = Field(..., description="LLM provider used.")
    usage: TokenUsage
    finish_reason: str | None = Field(
        default=None,
        description="Why the model stopped; a length/max_tokens value means truncated output.",
    )
    latency_ms: int = Field(..., ge=0, description="Wall-clock time of the LLM call.")
