"""HTTP transport for estimations: validate, delegate to the service, map errors."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.config import Settings, get_settings
from app.schemas.estimation import EstimationRequest, EstimationResponse
from app.services.llm_service import LLMServiceError, LLMTimeoutError, generate_estimation

logger = logging.getLogger(__name__)

router = APIRouter(tags=["estimations"])


@router.post(
    "/estimate",
    response_model=EstimationResponse,
    summary="Estimate a software project from a meeting transcription",
    responses={
        status.HTTP_502_BAD_GATEWAY: {"description": "The LLM provider failed."},
        status.HTTP_504_GATEWAY_TIMEOUT: {"description": "The LLM provider timed out."},
    },
)
async def create_estimation(
    request: EstimationRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> EstimationResponse:
    try:
        return await generate_estimation(request.transcription, settings)
    except LLMTimeoutError as exc:
        logger.error("estimation_failed reason=timeout error=%s", exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The LLM provider timed out. Please try again.",
        ) from exc
    except LLMServiceError as exc:
        logger.error("estimation_failed reason=provider_error error=%s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The LLM provider could not generate the estimation.",
        ) from exc
