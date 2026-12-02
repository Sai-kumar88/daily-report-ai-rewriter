import logging
from typing import Any, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from app.services.rewrite_service import (
    AIServiceError,
    AIAuthenticationError,
    AITimeoutError,
    AIUpstreamError,
    DEFAULT_REWRITE_MODE,
    RewriteMode,
    RewriteService,
    get_rewrite_service,
    resolve_rewrite_mode,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Daily Report Rewrite"])


class RewriteRequest(BaseModel):
    """Request payload for rewriting a daily report description."""

    description: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        description="The employee's original daily report description to rewrite.",
        examples=["fixed bug in login page where user cant click submit button"],
    )
    mode: RewriteMode = Field(
        default=DEFAULT_REWRITE_MODE,
        description=(
            "Desired rewrite format: 'normal' (default), 'precise', "
            "'bullet_points', 'elaborate', or 'other'."
        ),
        examples=[RewriteMode.NORMAL.value],
    )
    additional_content: Optional[str] = Field(
        default=None,
        max_length=2000,
        description="Optional additional content to combine with the previous daily report (used in 'other' mode).",
        examples=["also coordinated with QA team to verify the fix"],
    )

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Daily report description cannot be empty or solely whitespace.")
        if len(stripped) < 3:
            raise ValueError("Daily report description must contain at least 3 characters.")
        return stripped

    @field_validator("additional_content")
    @classmethod
    def validate_additional_content(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        stripped = v.strip()
        return stripped if stripped else None

    @field_validator("mode", mode="before")
    @classmethod
    def validate_mode(cls, v: Any) -> RewriteMode:
        return resolve_rewrite_mode(v)


class RewriteResponse(BaseModel):
    """Response payload containing the rewritten daily report."""

    original: str = Field(
        ...,
        description="The original daily report description submitted.",
    )
    rewritten: str = Field(
        ...,
        description="The professionally rewritten report output or clarification request.",
    )
    mode: RewriteMode = Field(
        default=DEFAULT_REWRITE_MODE,
        description="The rewrite format mode applied to the description.",
    )
    status: str = Field(
        default="success",
        description="Result status: 'success' or 'needs_clarification'.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "original": "fixed bug in login page where user cant click submit button",
                "rewritten": "Resolved an issue on the login page that prevented users from clicking the submit button.",
                "mode": "normal",
                "status": "success",
            }
        }
    }


@router.post(
    "/rewrite-daily-report",
    response_model=RewriteResponse,
    status_code=status.HTTP_200_OK,
    summary="Rewrite daily report into professional English",
    description=(
        "Accepts an employee's daily report description, an optional rewrite mode "
        "('normal', 'precise', 'bullet_points', 'elaborate', or 'other'), and optional "
        "additional content to integrate with the previous report. Corrects grammar and "
        "formats it into clear, professional English without inventing unrelated activities."
    ),
    responses={
        200: {"description": "Daily report successfully rewritten or clarification requested."},
        422: {"description": "Validation error (e.g. empty description, invalid input length, unsupported mode)."},
        502: {"description": "Upstream NVIDIA AI service error."},
        503: {"description": "AI service authentication failure or configuration missing."},
        504: {"description": "Upstream AI service timeout."},
    },
)
async def rewrite_daily_report(
    request: RewriteRequest = Body(
        ...,
        openapi_examples={
            "normal": {
                "summary": "1. Normal Rewrite (Default)",
                "description": "Rewrites the daily report into a clear, professional sentence.",
                "value": {
                    "description": "fixed bug in login page where user cant click submit button",
                    "mode": "normal",
                },
            },
            "precise": {
                "summary": "2. Precise",
                "description": "Produces a short, crisp, direct sentence.",
                "value": {
                    "description": "fixed bug in login page where user cant click submit button",
                    "mode": "precise",
                },
            },
            "bullet_points": {
                "summary": "3. Bullet Points",
                "description": "Expands the input into structured bullet points.",
                "value": {
                    "description": "fixed bug in login page where user cant click submit button",
                    "mode": "bullet_points",
                },
            },
            "elaborate": {
                "summary": "4. Elaborate Description",
                "description": "Expands the input into a detailed, multi-sentence description.",
                "value": {
                    "description": "fixed bug in login page where user cant click submit button",
                    "mode": "elaborate",
                },
            },
            "other": {
                "summary": "5. Other (Combine Previous & Additional Content)",
                "description": "Combines previous report text with additional follow-up content.",
                "value": {
                    "description": "fixed bug in login page where user cant click submit button",
                    "mode": "other",
                    "additional_content": "also updated the team on slack",
                },
            },
        },
    ),
    service: RewriteService = Depends(get_rewrite_service),
) -> RewriteResponse:
    """Handles daily report rewrite requests."""
    logger.info(
        "Received rewrite request. Mode: %s, Length: %d chars.",
        request.mode.value,
        len(request.description),
    )

    try:
        call_kwargs: dict[str, Any] = {"mode": request.mode}
        if request.additional_content is not None:
            call_kwargs["additional_content"] = request.additional_content

        rewritten_text, rewrite_status = await service.rewrite_daily_report(
            request.description,
            **call_kwargs,
        )
        return RewriteResponse(
            original=request.description,
            rewritten=rewritten_text,
            mode=request.mode,
            status=rewrite_status,
        )
    except AIAuthenticationError as exc:
        logger.error("Authentication error: %s", exc.message)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc
    except AITimeoutError as exc:
        logger.error("Timeout error: %s", exc.message)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=exc.message,
        ) from exc
    except AIUpstreamError as exc:
        logger.error("Upstream error: %s", exc.message)
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
        ) from exc
    except AIServiceError as exc:
        logger.error("General AI service error: %s", exc.message)
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
        ) from exc

