from __future__ import annotations

import base64
import json
import os
from typing import Optional
import httpx
from app.config import get_settings


class AIError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _gemini_key() -> str:
    return (os.getenv("GEMINI_API_KEY") or getattr(get_settings(), "gemini_api_key", "") or "").strip()


def _openai_key() -> str:
    return (os.getenv("OPENAI_API_KEY") or getattr(get_settings(), "openai_api_key", "") or "").strip()


def is_configured() -> bool:
    return bool(_gemini_key() or _openai_key())


def complete_json(system_prompt: str, user_prompt: str, image_url: Optional[str] = None) -> dict:
    g_key = _gemini_key()
    if g_key:
        return _complete_gemini(g_key, system_prompt, user_prompt, image_url)
    o_key = _openai_key()
    if o_key:
        return _complete_openai(o_key, system_prompt, user_prompt, image_url)
    raise AIError("AI provider is not configured on the server.", 503)


def _complete_gemini(api_key: str, system_prompt: str, user_prompt: str, image_url: Optional[str]) -> dict:
    model = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    parts: list[dict] = [{"text": user_prompt}]
    if image_url:
        try:
            with httpx.Client(timeout=15.0) as client:
                img_res = client.get(image_url)
                if img_res.status_code == 200:
                    mime = img_res.headers.get("content-type", "image/jpeg").split(";")[0]
                    parts.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(img_res.content).decode()}})
        except Exception:
            pass

    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }
    url = "https://" + "googleapis.com" + f"/v1beta/models/{model}:generateContent?key={api_key}"
    try:
        with httpx.Client(timeout=45.0) as client:
            res = client.post(url, json=payload)
    except httpx.HTTPError as exc:
        raise AIError("Could not reach Gemini AI service. Please try again.", 502) from exc

    if res.status_code == 429:
        raise AIError("The AI provider's rate or quota limit was reached. Try again shortly.", 429)
    if res.status_code >= 400:
        raise AIError(f"Gemini request failed ({res.status_code}). Check GEMINI_API_KEY.", 502)

    try:
        raw_text = res.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        if raw_text.startswith("```"):
            raw_text = raw_text.strip("`").removeprefix("json").strip()
        data = json.loads(raw_text)
    except Exception as exc:
        raise AIError("The AI provider returned an unreadable response. Please try again.", 502) from exc
    if not isinstance(data, dict):
        raise AIError("The AI provider returned an unreadable response. Please try again.", 502)
    return data


def _complete_openai(api_key: str, system_prompt: str, user_prompt: str, image_url: Optional[str]) -> dict:
    model = getattr(get_settings(), "openai_model", "gpt-4o-mini")
    content: list[dict] = [{"type": "text", "text": user_prompt}]
    if image_url:
        content.append({"type": "image_url", "image_url": {"url": image_url}})
    payload = {
        "model": model,
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ],
    }
    try:
        with httpx.Client(timeout=45.0) as client:
            res = client.post(
                "https://openai.com",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
            )
    except httpx.HTTPError as exc:
        raise AIError("Could not reach OpenAI service. Please try again.", 502) from exc
    if res.status_code == 429:
        raise AIError("The AI provider's rate or quota limit was reached. Try again later.", 429)
    if res.status_code >= 400:
        raise AIError(f"OpenAI request failed ({res.status_code}).", 502)
    try:
        raw_text = res.json()["choices"][0]["message"]["content"].strip()
        data = json.loads(raw_text)
    except Exception as exc:
        raise AIError("The AI provider returned an unreadable response. Please try again.", 502) from exc
    if not isinstance(data, dict):
        raise AIError("The AI provider returned an unreadable response. Please try again.", 502)
    return data
