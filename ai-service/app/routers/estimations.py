"""HTTP transport for estimations: validate, delegate to the service, map errors."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.config import Settings, get_settings
from app.schemas.estimation import ErrorResponse, EstimationRequest, EstimationResponse
from app.services.llm_service import LLMServiceError, LLMTimeoutError, generate_estimation

logger = logging.getLogger(__name__)

router = APIRouter(tags=["estimations"])


@router.post(
    "/estimate",
    summary="Estimate a software project from a meeting transcription",
    responses={
        status.HTTP_502_BAD_GATEWAY: {
            "model": ErrorResponse,
            "description": "The LLM provider failed.",
        },
        status.HTTP_504_GATEWAY_TIMEOUT: {
            "model": ErrorResponse,
            "description": "The LLM provider timed out.",
        },
    },
)
async def create_estimation(
    request: EstimationRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> EstimationResponse:
    """Return a Markdown estimation for the transcription, generated with CAG."""
    try:
        return await generate_estimation(request.transcription, settings)
    except LLMTimeoutError as exc:
        logger.exception("estimation_failed reason=timeout")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The LLM provider timed out. Please try again.",
        ) from exc
    except LLMServiceError as exc:
        logger.exception("estimation_failed reason=provider_error")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The LLM provider could not generate the estimation.",
        ) from exc
