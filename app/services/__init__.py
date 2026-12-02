"""Services package for Daily Report AI."""

from app.services.rewrite_service import (
    AIServiceError,
    AIAuthenticationError,
    AITimeoutError,
    AIUpstreamError,
    DEFAULT_REWRITE_MODE,
    RewriteMode,
    RewriteService,
    build_system_prompt,
    get_rewrite_service,
    resolve_rewrite_mode,
)

__all__ = [
    "AIServiceError",
    "AIAuthenticationError",
    "AITimeoutError",
    "AIUpstreamError",
    "DEFAULT_REWRITE_MODE",
    "RewriteMode",
    "RewriteService",
    "build_system_prompt",
    "get_rewrite_service",
    "resolve_rewrite_mode",
]

