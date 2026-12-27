"""Server-side client for an OpenAI-compatible chat completions API.

The API key stays in this process: it is never returned, logged, or included in errors.
"""

from __future__ import annotations

import json
import logging
from typing import Optional

import httpx

from app.config import get_settings

logger = logging.getLogger("rom.ai")


class AIError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def is_configured() -> bool:
    return bool(get_settings().openai_api_key.strip())


def complete_json(system: str, user: str, image_url: Optional[str] = None) -> dict:
    """Return the model's reply parsed as a JSON object."""
    settings = get_settings()
    if not is_configured():
        raise AIError(
            "The AI assistant is not configured. An administrator must set OPENAI_API_KEY on the server.",
            503,
        )
    content: object = user
    if image_url and image_url.lower().startswith("https://"):
        content = [
            {"type": "text", "text": user},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]
    try:
        response = httpx.post(
            f"{settings.openai_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key.strip()}"},
            json={
                "model": settings.openai_model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": content},
                ],
                "response_format": {"type": "json_object"},
            },
            timeout=settings.ai_timeout_seconds,
        )
    except httpx.TimeoutException as exc:
        raise AIError("The AI provider took too long to respond. Please try again.", 504) from exc
    except httpx.HTTPError as exc:
        logger.warning("AI provider request failed: %s", type(exc).__name__)
        raise AIError("Could not reach the AI provider.") from exc

    if response.status_code >= 400:
        # Provider error bodies can echo parts of the key, so only the status is logged.
        logger.warning("AI provider returned HTTP %s", response.status_code)
        if response.status_code in (401, 403):
            raise AIError("The AI provider rejected the server's API key.")
        if response.status_code == 429:
            raise AIError("The AI provider's rate or quota limit was reached. Try again later.", 429)
        raise AIError(f"The AI provider returned an error (HTTP {response.status_code}).")

    try:
        text = response.json()["choices"][0]["message"]["content"].strip()
        if text.startswith("```"):
            text = text.strip("`").removeprefix("json").strip()
        data = json.loads(text)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        raise AIError("The AI provider returned an unreadable response. Please try again.") from exc
    if not isinstance(data, dict):
        raise AIError("The AI provider returned an unreadable response. Please try again.")
    return data
