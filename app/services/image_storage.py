"""Image uploads to the public Supabase Storage bucket."""

from __future__ import annotations

import os
import re
import uuid
from urllib.parse import quote

import httpx


def upload_image_to_supabase(file_bytes: bytes, filename: str, content_type: str) -> str:
    """Upload an image and return its permanent public URL."""
    supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_KEY", "")
    if not supabase_url or not service_key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be configured.")
    if content_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise ValueError("Only PNG, JPEG, and WebP images are supported.")

    safe_filename = re.sub(r"[^A-Za-z0-9._-]", "_", filename.rsplit("/", 1)[-1]) or "image"
    unique_path = f"{uuid.uuid4().hex}/{safe_filename}"
    encoded_path = quote(unique_path, safe="/")
    response = httpx.post(
        f"{supabase_url}/storage/v1/object/mcq-images/{encoded_path}",
        content=file_bytes,
        headers={
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
            "Content-Type": content_type,
            "x-upsert": "false",
        },
        timeout=30.0,
    )
    response.raise_for_status()
    return f"{supabase_url}/storage/v1/object/public/mcq-images/{encoded_path}"
