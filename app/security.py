"""Small production auth and CSRF boundary for server-rendered forms."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

from fastapi import Request
from fastapi.responses import HTMLResponse


def csrf_token(secret: str) -> str:
    return hmac.new(secret.encode(), b"20q-form-v1", hashlib.sha256).hexdigest()


def valid_csrf(secret: str, token: str) -> bool:
    return bool(token) and hmac.compare_digest(csrf_token(secret), token)


def admin_authorized(request: Request) -> bool:
    if os.getenv("APP_ENV", "development") != "production":
        return True
    expected = os.getenv("APP_ADMIN_TOKEN", "")
    if len(expected) < 24:
        raise RuntimeError("APP_ADMIN_TOKEN with at least 24 characters is required in production")
    header = request.headers.get("Authorization", "")
    if not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:]).decode()
        username, password = decoded.split(":", 1)
    except (ValueError, UnicodeDecodeError):
        return False
    return secrets.compare_digest(username, "admin") and secrets.compare_digest(password, expected)


def require_admin(request: Request):
    if not admin_authorized(request):
        return HTMLResponse("Admin authentication required", status_code=401, headers={"WWW-Authenticate": "Basic realm=20Q"})
    return None
