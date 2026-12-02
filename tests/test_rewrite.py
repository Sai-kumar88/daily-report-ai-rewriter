import json
import pytest
import httpx
from unittest.mock import AsyncMock, patch

from app.config import Settings
from app.services.rewrite_service import (
    AIServiceError,
    AIAuthenticationError,
    AITimeoutError,
    AIUpstreamError,
    RewriteMode,
    RewriteService,
    build_system_prompt,
    resolve_rewrite_mode,
)


@pytest.fixture
def mock_settings():
    return Settings(
        NVIDIA_API_KEY="nvapi-test-valid-key",
        NVIDIA_BASE_URL="https://integrate.api.nvidia.com/v1",
        NVIDIA_MODEL="nvidia/nemotron-3.5-lightning-30b-a3b",
        REQUEST_TIMEOUT_SECONDS=5.0,
    )


@pytest.fixture
def sample_nvidia_success_response():
    return {
        "id": "chat-12345",
        "object": "chat.completion",
        "created": 1700000000,
        "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "Resolved an issue on the login page where users were unable to click the submit button.",
                },
                "finish_reason": "stop",
            }
        ],
    }


@pytest.mark.asyncio
async def test_rewrite_service_success(mock_settings, sample_nvidia_success_response):
    """Test successful rewrite using mock HTTP response."""
    mock_response = httpx.Response(
        status_code=200,
        json=sample_nvidia_success_response,
        request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
    )

    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(return_value=mock_response)

    service = RewriteService(settings=mock_settings, client=mock_client)
    rewritten, status_flag = await service.rewrite_daily_report("fixed bug in login page")

    assert status_flag == "success"
    assert rewritten == "Resolved an issue on the login page where users were unable to click the submit button."
    mock_client.post.assert_awaited_once()


@pytest.mark.asyncio
async def test_rewrite_service_clarification(mock_settings):
    """Test clarification response detection."""
    clarification_payload = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "Clarification needed: The activity description is ambiguous. Please specify which module was updated.",
                }
            }
        ]
    }
    mock_response = httpx.Response(
        status_code=200,
        json=clarification_payload,
        request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
    )

    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(return_value=mock_response)

    service = RewriteService(settings=mock_settings, client=mock_client)
    rewritten, status_flag = await service.rewrite_daily_report("did some work on the stuff")

    assert status_flag == "needs_clarification"
    assert "Clarification needed:" in rewritten


@pytest.mark.asyncio
async def test_rewrite_service_question_input(mock_settings):
    """Test that question-phrased input is rewritten as a work report rather than answered."""
    question_response = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "Working on deploying the codebase to Vercel and determining the necessary configuration files.",
                }
            }
        ]
    }
    mock_response = httpx.Response(
        status_code=200,
        json=question_response,
        request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
    )
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(return_value=mock_response)

    service = RewriteService(settings=mock_settings, client=mock_client)
    rewritten, status_flag = await service.rewrite_daily_report(
        "now these code i will deploy in vercel what files i need to add"
    )

    assert status_flag == "success"
    assert "deploying the codebase to Vercel" in rewritten
    assert "package.json" not in rewritten  # Asserts it did not give a tutorial / list files


@pytest.mark.asyncio
async def test_rewrite_service_missing_api_key():
    """Test that missing or empty API key raises AIAuthenticationError."""
    empty_key_settings = Settings(NVIDIA_API_KEY="")
    service = RewriteService(settings=empty_key_settings)

    with pytest.raises(AIAuthenticationError) as exc_info:
        await service.rewrite_daily_report("worked on task")

    assert "NVIDIA API key is not configured" in exc_info.value.message


@pytest.mark.asyncio
async def test_rewrite_service_unauthorized(mock_settings):
    """Test that HTTP 401 raises AIAuthenticationError."""
    mock_response = httpx.Response(
        status_code=401,
        text="Unauthorized",
        request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
    )
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(return_value=mock_response)

    service = RewriteService(settings=mock_settings, client=mock_client)

    with pytest.raises(AIAuthenticationError) as exc_info:
        await service.rewrite_daily_report("some description")

    assert "Invalid or unauthorized" in exc_info.value.message


@pytest.mark.asyncio
async def test_rewrite_service_upstream_500(mock_settings):
    """Test that upstream HTTP 500 error raises AIUpstreamError."""
    mock_response = httpx.Response(
        status_code=500,
        text="Internal Server Error",
        request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
    )
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(return_value=mock_response)

    service = RewriteService(settings=mock_settings, client=mock_client)

    with pytest.raises(AIUpstreamError) as exc_info:
        await service.rewrite_daily_report("some description")

    assert exc_info.value.status_code == 502


@pytest.mark.asyncio
async def test_rewrite_service_timeout(mock_settings):
    """Test that request timeout raises AITimeoutError."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(side_effect=httpx.TimeoutException("Connection timed out"))

    service = RewriteService(settings=mock_settings, client=mock_client)

    with pytest.raises(AITimeoutError) as exc_info:
        await service.rewrite_daily_report("some description")

    assert exc_info.value.status_code == 504


@pytest.mark.asyncio
async def test_rewrite_service_network_error(mock_settings):
    """Test that network connection errors raise AIUpstreamError."""
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(side_effect=httpx.ConnectError("Failed to resolve host"))

    service = RewriteService(settings=mock_settings, client=mock_client)

    with pytest.raises(AIUpstreamError) as exc_info:
        await service.rewrite_daily_report("some description")

    assert "Network error" in exc_info.value.message


@pytest.mark.asyncio
async def test_rewrite_service_empty_choices(mock_settings):
    """Test that empty choices in response raises AIUpstreamError."""
    mock_response = httpx.Response(
        status_code=200,
        json={"choices": []},
        request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
    )
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(return_value=mock_response)

    service = RewriteService(settings=mock_settings, client=mock_client)

    with pytest.raises(AIUpstreamError) as exc_info:
        await service.rewrite_daily_report("some description")

    assert "empty choice list" in exc_info.value.message


def test_clean_output():
    """Test output stripping of quotes and markdown blocks."""
    # Double quotes
    assert RewriteService._clean_output('"Completed code review."') == "Completed code review."
    # Single quotes
    assert RewriteService._clean_output("'Completed code review.'") == "Completed code review."
    # Markdown code blocks
    markdown_wrapped = "```\nImplemented the requested payment gateway webhook handler.\n```"
    assert (
        RewriteService._clean_output(markdown_wrapped)
        == "Implemented the requested payment gateway webhook handler."
    )
    # Surrounding whitespace
    assert RewriteService._clean_output("   Fixed bug.   ") == "Fixed bug."
    # Preamble stripping
    assert (
        RewriteService._clean_output("Here is the rewritten report: Resolved the login timeout issue.")
        == "Resolved the login timeout issue."
    )
    # Bullet normalization in bullet_points mode
    bullet_raw = "* Investigated API timeout\n• Added retry logic\n3. Verified response handling"
    assert (
        RewriteService._clean_output(bullet_raw, mode=RewriteMode.BULLET_POINTS)
        == "- Investigated API timeout\n- Added retry logic\n- Verified response handling"
    )


@pytest.mark.parametrize(
    ("raw_mode", "expected"),
    [
        (None, RewriteMode.NORMAL),
        ("", RewriteMode.NORMAL),
        ("   ", RewriteMode.NORMAL),
        ("normal", RewriteMode.NORMAL),
        ("Normal Rewrite", RewriteMode.NORMAL),
        ("Normal Rewrite (Default)", RewriteMode.NORMAL),
        ("precise", RewriteMode.PRECISE),
        ("PRECISE", RewriteMode.PRECISE),
        ("bullet_points", RewriteMode.BULLET_POINTS),
        ("Bullet Points", RewriteMode.BULLET_POINTS),
        ("elaborate", RewriteMode.ELABORATE),
        ("Elaborate Description", RewriteMode.ELABORATE),
        ("other", RewriteMode.OTHER),
        ("Other", RewriteMode.OTHER),
        ("add_more", RewriteMode.OTHER),
    ],
)
def test_resolve_rewrite_mode_defaults_and_aliases(raw_mode, expected):
    """Test mode normalization, default fallback, and friendly aliases."""
    assert resolve_rewrite_mode(raw_mode) == expected


def test_resolve_rewrite_mode_invalid():
    """Test invalid rewrite mode raises ValueError."""
    with pytest.raises(ValueError, match="Invalid rewrite mode"):
        resolve_rewrite_mode("poetic_story")


@pytest.mark.parametrize(
    ("mode", "expected_marker"),
    [
        (RewriteMode.NORMAL, "MODE: Normal Rewrite"),
        (RewriteMode.PRECISE, "MODE: Precise"),
        (RewriteMode.BULLET_POINTS, "MODE: Bullet Points"),
        (RewriteMode.ELABORATE, "MODE: Elaborate Description"),
        (RewriteMode.OTHER, "MODE: Other"),
    ],
)
def test_build_system_prompt_all_modes(mode, expected_marker):
    """Test each rewrite mode builds a prompt with core rules and mode-specific instructions."""
    prompt = build_system_prompt(mode)
    assert "STRICT GROUNDING" in prompt
    assert "NEVER answer questions" in prompt
    assert "Vary your sentence openings" in prompt
    assert expected_marker in prompt


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [
        RewriteMode.NORMAL,
        RewriteMode.PRECISE,
        RewriteMode.BULLET_POINTS,
        RewriteMode.ELABORATE,
        RewriteMode.OTHER,
    ],
)
async def test_rewrite_service_sends_mode_specific_prompt(mock_settings, mode):
    """Test that RewriteService sends the system prompt matching the selected mode."""
    mock_response = httpx.Response(
        status_code=200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "- Investigated login bug\n- Fixed submit button handler"
                        if mode == RewriteMode.BULLET_POINTS
                        else "Resolved the submit button issue on the login page.",
                    }
                }
            ]
        },
        request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
    )
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(return_value=mock_response)

    service = RewriteService(settings=mock_settings, client=mock_client)
    rewritten, status_flag = await service.rewrite_daily_report("fixed bug in login page", mode=mode)

    assert status_flag == "success"
    assert rewritten
    sent_payload = mock_client.post.call_args.kwargs["json"]
    assert sent_payload["messages"][0]["content"] == build_system_prompt(mode)
    assert sent_payload["messages"][1]["content"] == "fixed bug in login page"


@pytest.mark.asyncio
async def test_rewrite_service_combines_additional_content(mock_settings):
    """Test that RewriteService includes both previous and additional content when provided."""
    mock_response = httpx.Response(
        status_code=200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Resolved BBHS fee module issues raised by the team and completed verification with QA.",
                    }
                }
            ]
        },
        request=httpx.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions"),
    )
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post = AsyncMock(return_value=mock_response)

    service = RewriteService(settings=mock_settings, client=mock_client)
    rewritten, status_flag = await service.rewrite_daily_report(
        "Worked on resolving BBHS fee module issues raised by the team.",
        mode=RewriteMode.OTHER,
        additional_content="completed verification with QA",
    )

    assert status_flag == "success"
    assert "verification with QA" in rewritten
    sent_payload = mock_client.post.call_args.kwargs["json"]
    user_msg = sent_payload["messages"][1]["content"]
    assert "Previous daily report content:" in user_msg
    assert "Additional content to integrate:" in user_msg
    assert "completed verification with QA" in user_msg


