import pytest
from unittest.mock import AsyncMock, patch
import httpx
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.services.rewrite_service import (
    AIAuthenticationError,
    AITimeoutError,
    AIUpstreamError,
    RewriteMode,
    RewriteService,
    get_rewrite_service,
)


@pytest.fixture
def mock_service():
    """Returns a mock RewriteService instance."""
    service = AsyncMock(spec=RewriteService)
    return service


@pytest.mark.asyncio
async def test_health_check():
    """Test the /health endpoint returns 200 and healthy status."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert "service" in data
        assert "version" in data


@pytest.mark.asyncio
async def test_rewrite_success(mock_service):
    """Test successful rewrite request with mocked service."""
    mock_service.rewrite_daily_report.return_value = (
        "Refactored the authentication middleware to enhance session security.",
        "success",
    )
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {"description": "refactored auth middleware for session security"}
        response = await client.post("/api/rewrite-daily-report", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["original"] == "refactored auth middleware for session security"
        assert data["rewritten"] == "Refactored the authentication middleware to enhance session security."
        assert data["status"] == "success"

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_rewrite_clarification(mock_service):
    """Test response when input requires clarification."""
    mock_service.rewrite_daily_report.return_value = (
        "Clarification needed: Please provide more details regarding what components were tested.",
        "needs_clarification",
    )
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {"description": "did testing on stuff"}
        response = await client.post("/api/rewrite-daily-report", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "needs_clarification"
        assert "Clarification needed:" in data["rewritten"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_rewrite_empty_description():
    """Test validation error when description is empty string."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/rewrite-daily-report", json={"description": ""})
        assert response.status_code == 422
        data = response.json()
        assert data["error"] == "Validation Error"


@pytest.mark.asyncio
async def test_rewrite_whitespace_only():
    """Test validation error when description contains only whitespace."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/rewrite-daily-report", json={"description": "     "})
        assert response.status_code == 422
        data = response.json()
        assert data["error"] == "Validation Error"


@pytest.mark.asyncio
async def test_rewrite_too_short():
    """Test validation error when description is less than 3 characters."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/rewrite-daily-report", json={"description": "ab"})
        assert response.status_code == 422
        data = response.json()
        assert data["error"] == "Validation Error"


@pytest.mark.asyncio
async def test_rewrite_too_long():
    """Test validation error when description exceeds 2000 characters."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        long_text = "x" * 2001
        response = await client.post("/api/rewrite-daily-report", json={"description": long_text})
        assert response.status_code == 422
        data = response.json()
        assert data["error"] == "Validation Error"


@pytest.mark.asyncio
async def test_rewrite_missing_field():
    """Test validation error when payload misses description field."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/rewrite-daily-report", json={})
        assert response.status_code == 422
        data = response.json()
        assert data["error"] == "Validation Error"


@pytest.mark.asyncio
async def test_rewrite_ai_upstream_failure(mock_service):
    """Test handling of 502 Bad Gateway when upstream AI fails."""
    mock_service.rewrite_daily_report.side_effect = AIUpstreamError("Upstream service failed", status_code=502)
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {"description": "fixed server crash issue"}
        response = await client.post("/api/rewrite-daily-report", json=payload)
        assert response.status_code == 502
        assert "Upstream service failed" in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_rewrite_ai_timeout(mock_service):
    """Test handling of 504 Gateway Timeout when upstream AI times out."""
    mock_service.rewrite_daily_report.side_effect = AITimeoutError()
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {"description": "fixed server crash issue"}
        response = await client.post("/api/rewrite-daily-report", json=payload)
        assert response.status_code == 504
        assert "timed out" in response.json()["detail"]

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_rewrite_ai_auth_error(mock_service):
    """Test handling of 503 when API key is missing or unauthorized."""
    mock_service.rewrite_daily_report.side_effect = AIAuthenticationError()
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {"description": "fixed server crash issue"}
        response = await client.post("/api/rewrite-daily-report", json=payload)
        assert response.status_code == 503
        assert "authentication" in response.json()["detail"].lower()

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_openapi_and_docs_available():
    """Test that OpenAPI schema and Swagger documentation are reachable."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        docs_response = await client.get("/docs")
        assert docs_response.status_code == 200

        schema_response = await client.get("/openapi.json")
        assert schema_response.status_code == 200
        schema = schema_response.json()
        assert schema["info"]["title"] == "Daily Report AI"
        assert "/api/rewrite-daily-report" in schema["paths"]
        assert "/health" in schema["paths"]

        post_body = schema["paths"]["/api/rewrite-daily-report"]["post"]["requestBody"]["content"]["application/json"]
        assert set(post_body["examples"].keys()) == {"normal", "precise", "bullet_points", "elaborate", "other"}
        assert schema["components"]["schemas"]["RewriteMode"]["enum"] == [
            "normal",
            "precise",
            "bullet_points",
            "elaborate",
            "other",
        ]


@pytest.mark.asyncio
async def test_root_serves_frontend():
    """Test that GET / serves the interactive HTML frontend."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/")
        assert response.status_code == 200
        assert "Daily Report AI" in response.text


@pytest.mark.asyncio
async def test_static_assets_available():
    """Test that static CSS and JS assets are served properly."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        css_res = await client.get("/static/style.css")
        assert css_res.status_code == 200
        assert "var(--bg-page)" in css_res.text

        js_res = await client.get("/static/app.js")
        assert js_res.status_code == 200
        assert "reportInput" in js_res.text
        assert "additionalInput" in js_res.text
        assert "rewriteMode" in js_res.text
        assert "copyBtn" in js_res.text
        assert "undoBtn" in js_res.text


@pytest.mark.asyncio
async def test_frontend_contains_rewrite_dropdown_options():
    """Test that the HTML UI includes all five rewrite dropdown options in single-box mode."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/")
        assert response.status_code == 200
        html = response.text
        assert 'id="rewriteMode"' in html
        assert 'id="additionalInput"' in html
        assert 'id="reportOutput"' not in html
        assert "Normal Rewrite (Default)" in html
        assert "Precise" in html
        assert "Bullet Points" in html
        assert "Elaborate Description" in html
        assert "Other" in html


@pytest.mark.asyncio
@pytest.mark.parametrize("extra_payload", [{}, {"mode": None}, {"mode": ""}])
async def test_rewrite_defaults_to_normal_mode(mock_service, extra_payload):
    """Test that omitting mode or passing null/empty falls back to Normal Rewrite."""
    mock_service.rewrite_daily_report.return_value = (
        "Resolved the login page submission issue.",
        "success",
    )
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {"description": "fixed login submit issue", **extra_payload}
        response = await client.post("/api/rewrite-daily-report", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["mode"] == "normal"
        assert data["status"] == "success"
        mock_service.rewrite_daily_report.assert_awaited_once_with(
            "fixed login submit issue",
            mode=RewriteMode.NORMAL,
        )

    app.dependency_overrides.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode_value", "expected_enum", "sample_output"),
    [
        ("normal", RewriteMode.NORMAL, "Resolved the login page issue affecting form submission."),
        ("precise", RewriteMode.PRECISE, "Fixed the login page submit button bug."),
        (
            "bullet_points",
            RewriteMode.BULLET_POINTS,
            "- Investigated the login page submission failure\n- Fixed the submit button click issue",
        ),
        (
            "elaborate",
            RewriteMode.ELABORATE,
            "Addressed an issue on the login page that prevented users from clicking the submit button. Verified the interaction flow to restore normal form submission.",
        ),
    ],
)
async def test_rewrite_with_all_modes(mock_service, mode_value, expected_enum, sample_output):
    """Test POST /api/rewrite-daily-report with each of the four rewrite modes."""
    mock_service.rewrite_daily_report.return_value = (sample_output, "success")
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "description": "fixed bug in login page where user cant click submit button",
            "mode": mode_value,
        }
        response = await client.post("/api/rewrite-daily-report", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["mode"] == mode_value
        assert data["rewritten"] == sample_output
        assert data["status"] == "success"
        mock_service.rewrite_daily_report.assert_awaited_once_with(
            "fixed bug in login page where user cant click submit button",
            mode=expected_enum,
        )

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_rewrite_invalid_mode():
    """Test validation error when an unsupported rewrite mode is provided."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/rewrite-daily-report",
            json={"description": "fixed login bug", "mode": "unsupported_mode"},
        )
        assert response.status_code == 422
        data = response.json()
        assert data["error"] == "Validation Error"


@pytest.mark.asyncio
async def test_rewrite_with_other_mode_and_additional_content(mock_service):
    """Test POST /api/rewrite-daily-report with 'other' mode and additional_content."""
    combined_output = (
        "Resolved BBHS fee module issues raised by the team and coordinated deployment verification."
    )
    mock_service.rewrite_daily_report.return_value = (combined_output, "success")
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "description": "Worked on resolving BBHS fee module issues raised by the team.",
            "mode": "other",
            "additional_content": "coordinated deployment verification",
        }
        response = await client.post("/api/rewrite-daily-report", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["mode"] == "other"
        assert data["rewritten"] == combined_output
        assert data["status"] == "success"
        mock_service.rewrite_daily_report.assert_awaited_once_with(
            "Worked on resolving BBHS fee module issues raised by the team.",
            mode=RewriteMode.OTHER,
            additional_content="coordinated deployment verification",
        )

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_rewrite_whitespace_additional_content_ignored(mock_service):
    """Test that whitespace-only additional_content normalizes to None."""
    mock_service.rewrite_daily_report.return_value = ("Resolved the login issue.", "success")
    app.dependency_overrides[get_rewrite_service] = lambda: mock_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "description": "fixed login issue",
            "mode": "other",
            "additional_content": "    ",
        }
        response = await client.post("/api/rewrite-daily-report", json=payload)

        assert response.status_code == 200
        mock_service.rewrite_daily_report.assert_awaited_once_with(
            "fixed login issue",
            mode=RewriteMode.OTHER,
        )

    app.dependency_overrides.clear()


