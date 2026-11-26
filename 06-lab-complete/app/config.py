"""
Config — 12-Factor: mọi cấu hình đọc từ biến môi trường.

Không có secret nào nằm trong code: AGENT_API_KEY mặc định rỗng (rỗng = từ chối mọi request),
giá trị thật đặt qua env / .env / biến của nền tảng deploy. Danh sách biến: xem .env.example.
"""
import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        raise ValueError(f"{name} must be an integer, got {os.getenv(name)!r}")


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        raise ValueError(f"{name} must be a number, got {os.getenv(name)!r}")


@dataclass
class Settings:
    port: int = field(default_factory=lambda: _int("PORT", 8000))
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))
    app_version: str = field(default_factory=lambda: os.getenv("APP_VERSION", "1.0.0"))
    agent_api_key: str = field(default_factory=lambda: os.getenv("AGENT_API_KEY", ""))
    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    rate_limit_per_minute: int = field(default_factory=lambda: _int("RATE_LIMIT_PER_MINUTE", 10))
    daily_budget_usd: float = field(default_factory=lambda: _float("DAILY_BUDGET_USD", 1.0))

    def validate(self) -> "Settings":
        """Fail fast ở production nếu thiếu cấu hình bắt buộc."""
        if self.environment == "production" and not self.agent_api_key:
            raise ValueError("AGENT_API_KEY must be set when ENVIRONMENT=production")
        return self


settings = Settings().validate()
