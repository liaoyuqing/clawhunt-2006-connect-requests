"""运行期配置：一律从环境变量读取，代码中不写默认口令。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache


class ConfigError(RuntimeError):
    """缺少必需的环境变量。"""


@dataclass(frozen=True)
class Settings:
    database_url: str
    daily_limit_per_contact: int
    message_max_chars: int
    timezone: str


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"环境变量 {name} 未设置；连接串只从环境变量读取")
    return value


def _positive_int(name: str, fallback: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return fallback
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"环境变量 {name} 必须是整数") from exc
    if value <= 0:
        raise ConfigError(f"环境变量 {name} 必须为正整数")
    return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        database_url=_required("DATABASE_URL"),
        daily_limit_per_contact=_positive_int("CONNECT_REQUEST_DAILY_LIMIT", 10),
        message_max_chars=_positive_int("CONNECT_REQUEST_MESSAGE_MAX_CHARS", 200),
        timezone=os.environ.get("APP_TIMEZONE", "").strip() or "Asia/Shanghai",
    )


def reset_settings_cache() -> None:
    get_settings.cache_clear()

