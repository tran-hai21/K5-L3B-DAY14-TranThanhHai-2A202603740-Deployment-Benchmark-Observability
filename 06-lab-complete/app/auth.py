"""
API Key authentication (tiêu chí 6).

- Client gửi header X-API-Key.
- Key phải trùng biến môi trường AGENT_API_KEY.
- Thiếu hoặc sai key -> HTTP 401.
"""
from __future__ import annotations

import hmac

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from .config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Dependency cho FastAPI: Depends(verify_api_key)."""
    expected = settings.agent_api_key
    if not api_key or not expected or not hmac.compare_digest(str(api_key), str(expected)):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return api_key
