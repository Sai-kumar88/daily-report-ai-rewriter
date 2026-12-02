from enum import Enum
import logging
import re
from typing import Dict, Optional, Tuple, Union
import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class RewriteMode(str, Enum):
    """Supported daily report rewrite formatting modes."""

    NORMAL = "normal"
    PRECISE = "precise"
    BULLET_POINTS = "bullet_points"
    ELABORATE = "elaborate"
    OTHER = "other"


DEFAULT_REWRITE_MODE = RewriteMode.NORMAL

_MODE_ALIASES: Dict[str, RewriteMode] = {
    "normal": RewriteMode.NORMAL,
    "normal_rewrite": RewriteMode.NORMAL,
    "normal_rewrite_(default)": RewriteMode.NORMAL,
    "default": RewriteMode.NORMAL,
    "precise": RewriteMode.PRECISE,
    "bullet_points": RewriteMode.BULLET_POINTS,
    "bullet_point": RewriteMode.BULLET_POINTS,
    "bullets": RewriteMode.BULLET_POINTS,
    "bullet": RewriteMode.BULLET_POINTS,
    "elaborate": RewriteMode.ELABORATE,
    "elaborate_description": RewriteMode.ELABORATE,
    "other": RewriteMode.OTHER,
    "add_more": RewriteMode.OTHER,
    "append": RewriteMode.OTHER,
}

BASE_SYSTEM_RULES = """You are a strict Employee Daily Work Report Rewriter, NOT a conversational assistant or Q&A chatbot.

CORE RULES:
1. NEVER answer questions, provide tutorials, explain instructions, or give technical advice.
2. Even if the input is phrased as a question, conversational thought, or query, you must NEVER answer it. Instead, REWRITE it into a professional employee daily work activity or task report.
   - Example Input: "now these code i will deploy in vercel what files i need to add"
     Rewritten Output: "Worked on preparing the codebase for Vercel deployment and identifying the required configuration files."
   - Example Input: "how to fix memory leak in worker"
     Rewritten Output: "Investigated memory leak issues in the background worker process."
3. Correct all spelling, grammar, punctuation, and informal shorthand.
4. Maintain proper sentence structure, original context, and professional business English.
5. Vary your sentence openings and phrasing naturally. Never rely on repetitive sentence patterns or stock templates.
6. STRICT GROUNDING (NO UNRELATED INFORMATION): Use ONLY the topics, modules, entities, teams, and actions provided by the user. NEVER introduce unrelated domain concepts, technical tools, or fabricated details (for example, if the user mentions "fees module issues", do NOT invent "billing discrepancies", "pricing rules", "transaction logs", "financial reporting", "CSS", "SQL", or "QA testing"). Elaborate strictly by unpacking the user's stated context, work effort, and outcome in fuller professional phrasing.
7. If the input is completely incoherent gibberish with no identifiable work context (e.g. "asdfghjk 1234"), return: "Clarification needed: [brief explanation]".
8. OUTPUT FORMAT RESTRICTION: Return ONLY the rewritten description or bullet points (or clarification notice). NEVER include greetings, explanations, preambles (such as "Here is the rewritten report:"), closing notes, markdown code fences, or surrounding quotation marks."""

MODE_INSTRUCTIONS: Dict[RewriteMode, str] = {
    RewriteMode.NORMAL: """MODE: Normal Rewrite (Level 2 - Standard Professional)
- Rewrite the user's input into 1 to 2 clear, well-developed professional sentences (more complete and descriptive than Precise, while remaining concise).
- Clearly articulate the action taken, the subject/module involved, any stakeholder/team context mentioned, and the outcome.
- Do NOT format the output as bullet points.""",
    RewriteMode.PRECISE: """MODE: Precise (Level 1 - Shortest)
- Rewrite the user's input into ONE very short, crisp, direct sentence (roughly 6 to 12 words).
- Strip filler words ("Worked on", "Successfully", "Today I") and lead directly with a concise action verb (e.g., "Resolved...", "Fixed...", "Updated...").
- Do NOT use bullet points or multiple sentences.""",
    RewriteMode.BULLET_POINTS: """MODE: Bullet Points (Level 3 - Structured Breakdown)
- Expand the user's input into 3 to 5 clear, distinct, well-structured bullet points using "- " at the start of each line.
- Unpack each aspect present in the user's statement (such as the task focus/area, reported concerns or team context, work carried out, and completion/resolution) into separate, meaningful bullets without repeating the exact same sentence twice.
- Stay 100% grounded in the user's words—never invent unmentioned tools, logs, or unrelated tasks.
- Example Input: "fixed bug in login page where user cant click submit button"
  Example Output:
  - Reviewed the reported issue affecting the login page submit button
  - Investigated the problem preventing users from clicking the submit button
  - Implemented the fix on the login page to restore submit button functionality
  - Completed the resolution so users can submit the login form normally
- Output ONLY the bullet points with no heading, intro sentence, or summary.""",
    RewriteMode.ELABORATE: """MODE: Elaborate Description (Level 4 - Most Detailed)
- Expand the user's input into a full, well-structured paragraph of 3 to 4 distinct, complete sentences (must be noticeably longer and more detailed than Normal Rewrite—NEVER output just 1 sentence).
- Build depth strictly from the user's stated information by cleanly separating: (1) the daily work focus and context, (2) the specific module/issue or team-raised concern addressed, (3) the work carried out to address it, and (4) the completed resolution/current state.
- Stay 100% faithful to the user's topic—never fabricate unmentioned tools, pricing/billing terms, logs, or unrelated processes.
- Example Input: "fixed bug in login page where user cant click submit button"
  Example Output: "Focused on addressing a usability issue identified on the login page that prevented users from clicking the submit button. Reviewed the affected login page behavior to understand why the submit interaction was blocked for users. Applied the necessary fix to the login page so the submit button responds properly as expected. With this issue resolved, users can now complete their login submission without interruption."
- Do NOT use bullet points, headings, or conversational commentary.""",
    RewriteMode.OTHER: """MODE: Other (Combine Previous & Additional Content)
- Seamlessly combine the employee's previous input with the newly provided additional input into a cohesive, detailed professional report (2 to 4 well-connected sentences).
- Ensure every stated point from BOTH the previous input and the additional input is clearly included with smooth transitions and zero unrelated inventions.
- Maintain proper grammar, varied natural phrasing, and professional business English.
- Return ONLY the combined daily report description without preambles or explanations.""",
}

_PREAMBLE_PATTERN = re.compile(
    r"^(?:here (?:is|are) (?:the |your )?(?:rewritten |revised |updated )?"
    r"(?:daily )?(?:report|description|bullet points|bullets|output|version)"
    r"|rewritten (?:daily )?(?:report|description|output)"
    r"|bullet points|output)\s*:\s*",
    flags=re.IGNORECASE,
)


def resolve_rewrite_mode(mode: Optional[Union[RewriteMode, str]]) -> RewriteMode:
    """Normalizes and validates a rewrite mode input, defaulting to NORMAL when omitted or empty."""
    if mode is None:
        return DEFAULT_REWRITE_MODE
    if isinstance(mode, RewriteMode):
        return mode
    if isinstance(mode, str):
        stripped = mode.strip()
        if not stripped:
            return DEFAULT_REWRITE_MODE
        normalized = re.sub(r"[\s-]+", "_", stripped.lower())
        if normalized in _MODE_ALIASES:
            return _MODE_ALIASES[normalized]
    valid_modes = ", ".join(m.value for m in RewriteMode)
    raise ValueError(f"Invalid rewrite mode '{mode}'. Supported options are: {valid_modes}.")


def build_system_prompt(mode: Optional[Union[RewriteMode, str]] = None) -> str:
    """Builds the full system prompt for the requested rewrite mode."""
    resolved_mode = resolve_rewrite_mode(mode)
    return f"{BASE_SYSTEM_RULES}\n\n{MODE_INSTRUCTIONS[resolved_mode]}"


SYSTEM_PROMPT = build_system_prompt(DEFAULT_REWRITE_MODE)


class AIServiceError(Exception):
    """Base exception for AI Service errors."""

    def __init__(self, message: str, status_code: int = 500):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class AIAuthenticationError(AIServiceError):
    """Raised when the NVIDIA API key is invalid or missing."""

    def __init__(self, message: str = "NVIDIA API authentication failed. Please verify NVIDIA_API_KEY."):
        super().__init__(message, status_code=503)


class AITimeoutError(AIServiceError):
    """Raised when the AI service request times out."""

    def __init__(self, message: str = "Upstream AI model request timed out. Please try again later."):
        super().__init__(message, status_code=504)


class AIUpstreamError(AIServiceError):
    """Raised when the upstream AI service returns an unexpected error."""

    def __init__(self, message: str = "Upstream AI service encountered an error.", status_code: int = 502):
        super().__init__(message, status_code=status_code)


class RewriteService:
    """Service responsible for rewriting daily reports using NVIDIA AI NIM endpoint."""

    def __init__(self, settings: Optional[Settings] = None, client: Optional[httpx.AsyncClient] = None):
        self.settings = settings or get_settings()
        self._client = client
        self._owns_client = client is None

    async def get_client(self) -> httpx.AsyncClient:
        """Returns or creates the HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.settings.REQUEST_TIMEOUT_SECONDS)
            self._owns_client = True
        elif self._owns_client and getattr(self._client, "is_closed", False) is True:
            self._client = httpx.AsyncClient(timeout=self.settings.REQUEST_TIMEOUT_SECONDS)
        return self._client

    async def close(self) -> None:
        """Close the HTTP client if owned by this service."""
        if self._owns_client and self._client and not self._client.is_closed:
            await self._client.aclose()

    @staticmethod
    def _clean_output(text: Optional[str], mode: RewriteMode = DEFAULT_REWRITE_MODE) -> str:
        """Strips wrapping quotes, code fences, preambles, and excess whitespace from model output."""
        if not text:
            return ""
        cleaned = text.strip()
        # Remove surrounding markdown blocks if present
        if cleaned.startswith("```") and cleaned.endswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 2:
                cleaned = "\n".join(lines[1:-1]).strip()
        # Remove repeated prompt prefix if echoed by model
        if "Daily report to rewrite:" in cleaned:
            cleaned = cleaned.split("Daily report to rewrite:")[-1].strip()
            if "\n\n" in cleaned:
                cleaned = cleaned.split("\n\n")[-1].strip()
        # Strip accidental conversational preamble if followed by actual content
        without_preamble = _PREAMBLE_PATTERN.sub("", cleaned, count=1).strip()
        if without_preamble:
            cleaned = without_preamble
        # Remove wrapping single or double quotes
        if (cleaned.startswith('"') and cleaned.endswith('"')) or (
            cleaned.startswith("'") and cleaned.endswith("'")
        ):
            cleaned = cleaned[1:-1].strip()
        # Normalize bullet markers when bullet points mode is active
        if mode == RewriteMode.BULLET_POINTS:
            normalized_lines = []
            for line in cleaned.splitlines():
                stripped_line = line.strip()
                if not stripped_line:
                    continue
                stripped_line = re.sub(r"^(?:[*•]+|\d+[.)])\s*", "- ", stripped_line)
                if not stripped_line.startswith("- "):
                    stripped_line = f"- {stripped_line}"
                normalized_lines.append(stripped_line)
            cleaned = "\n".join(normalized_lines)
        return cleaned

    @staticmethod
    def _is_clarification_response(text: str) -> bool:
        """Detects if the AI output is requesting clarification rather than rewriting."""
        lowered = text.lower()
        clarification_markers = [
            "clarification needed",
            "needs clarification",
            "clarification required",
            "input requires clarification",
            "please clarify",
            "please provide more details",
        ]
        return any(marker in lowered for marker in clarification_markers)

    async def rewrite_daily_report(
        self,
        description: str,
        mode: Optional[Union[RewriteMode, str]] = None,
        additional_content: Optional[str] = None,
    ) -> Tuple[str, str]:
        """Rewrites the employee daily report description into the requested professional format.

        Args:
            description: The raw daily report text (or previous report when combining in 'other' mode).
            mode: The desired rewrite format ('normal', 'precise', 'bullet_points', 'elaborate', 'other').
                Defaults to 'normal' when omitted or empty.
            additional_content: Optional follow-up content to combine with ``description``.

        Returns:
            A tuple of (rewritten_text, status) where status is either 'success' or 'needs_clarification'.

        Raises:
            AIAuthenticationError: If API key is not configured or rejected.
            AITimeoutError: If the upstream call times out.
            AIUpstreamError: If the upstream service fails.
            ValueError: If an unsupported rewrite mode is provided.
        """
        resolved_mode = resolve_rewrite_mode(mode)
        system_prompt = build_system_prompt(resolved_mode)
        cleaned_additional = additional_content.strip() if additional_content else ""
        if cleaned_additional:
            user_content = (
                f"Previous daily report content:\n{description.strip()}\n\n"
                f"Additional content to integrate:\n{cleaned_additional}"
            )
        else:
            user_content = description.strip()

        api_key = self.settings.NVIDIA_API_KEY.strip()
        if not api_key or api_key == "your_nvidia_api_key_here":
            logger.error("NVIDIA API key is missing or not configured.")
            raise AIAuthenticationError(
                "NVIDIA API key is not configured. Please set a valid NVIDIA_API_KEY in the environment."
            )

        endpoint_url = f"{self.settings.NVIDIA_BASE_URL.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = {
            "model": self.settings.NVIDIA_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "chat_template_kwargs": {"thinking": False},
            "temperature": 0.25,
            "top_p": 0.75,
            "max_tokens": 1024,
        }

        client = await self.get_client()

        logger.info(
            "Calling NVIDIA AI endpoint for model: %s (mode: %s, input length: %d)",
            self.settings.NVIDIA_MODEL,
            resolved_mode.value,
            len(description),
        )

        try:
            response = await client.post(
                endpoint_url,
                headers=headers,
                json=payload,
                timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException as exc:
            logger.error("Timeout occurred while calling NVIDIA API: %s", str(exc))
            raise AITimeoutError() from exc
        except httpx.RequestError as exc:
            logger.error("Network error while connecting to NVIDIA API: %s", str(exc))
            raise AIUpstreamError(f"Network error connecting to AI service: {exc.__class__.__name__}") from exc

        if response.status_code == 401 or response.status_code == 403:
            logger.error("NVIDIA API authentication failure. Status: %d", response.status_code)
            raise AIAuthenticationError("Invalid or unauthorized NVIDIA API credentials.")

        if response.status_code != 200:
            logger.error(
                "NVIDIA API returned error status: %d, body: %s",
                response.status_code,
                response.text[:200],
            )
            raise AIUpstreamError(
                f"Upstream AI service error (HTTP {response.status_code}).",
                status_code=502,
            )

        try:
            data = response.json()
            choices = data.get("choices", [])
            if not choices:
                logger.error("NVIDIA API response contained no choices: %s", data)
                raise AIUpstreamError("AI service returned an empty choice list.")

            message = choices[0].get("message", {}) or {}
            content = message.get("content")
            if not content and "reasoning_content" in message:
                content = message.get("reasoning_content")

            cleaned_content = self._clean_output(content or "", mode=resolved_mode)

            if not cleaned_content:
                logger.error("AI service returned empty content.")
                raise AIUpstreamError("AI service returned an empty response.")

            status = "needs_clarification" if self._is_clarification_response(cleaned_content) else "success"
            return cleaned_content, status

        except (ValueError, KeyError) as exc:
            logger.error("Failed to parse NVIDIA API response JSON: %s", str(exc))
            raise AIUpstreamError("Failed to parse response from AI service.") from exc


_service_instance: Optional[RewriteService] = None


def get_rewrite_service() -> RewriteService:
    """Dependency provider returning singleton RewriteService."""
    global _service_instance
    if _service_instance is None:
        _service_instance = RewriteService()
    return _service_instance
