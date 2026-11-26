"""
API Key authentication (tiêu chí 6).

Client gửi header X-API-Key; phải trùng AGENT_API_KEY. Thiếu hoặc sai → 401.
auto_error=False để tự trả 401 (mặc định FastAPI sẽ trả 403 khi thiếu header).
"""
import hashlib
import hmac

from fastapi import HTTPException, Security
from fastapi.security.api_key import APIKeyHeader

from app.config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: str | None = Security(api_key_header)) -> str:
    """Dependency cho /ask. Trả về API key hợp lệ (dùng làm khóa rate limit)."""
    expected = settings.agent_api_key
    # compare_digest: so sánh thời gian không đổi; key rỗng trên server = từ chối tất cả
    if not api_key or not expected or not hmac.compare_digest(api_key, expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key. Include header: X-API-Key: <key>",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return api_key


def key_id(api_key: str) -> str:
    """Định danh ngắn của key để đặt tên khóa Redis/log, không để lộ key thật."""
    return hashlib.sha256(api_key.encode()).hexdigest()[:16]
