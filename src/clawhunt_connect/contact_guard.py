"""留言联系方式检测：手机号（11 位及 +86/分隔符写法）、邮箱（含点与加号）、微信号。"""

from __future__ import annotations

import re
import unicodedata

# 中国大陆手机号：1[3-9] 开头 11 位，允许 +86 / 0086 前缀与空格、连字符分组，前后不得紧邻数字。
PHONE_PATTERN = re.compile(
    r"(?<![0-9])(?:(?:\+|00)?86[\s-]?)?1[3-9]\d(?:[\s-]?\d{4}){2}(?![0-9])"
)

# 邮箱：本地部分允许点、下划线、百分号、加号；域名至少一个点。全角＠先由 NFKC 归一。
EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+"
)

# 微信号：必须有前缀词或 wxid_ 形态，避免把普通英文单词误判为微信号。
WECHAT_PATTERN = re.compile(
    r"(?:wxid_[A-Za-z0-9]{4,}|(?:微信|weixin|wechat|WA|wx|vx|v信|威信)\s*(?:号|id)?\s*[:：=]?\s*[A-Za-z][-_A-Za-z0-9]{5,19})",
    re.IGNORECASE,
)

CHECKS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("phone", PHONE_PATTERN),
    ("email", EMAIL_PATTERN),
    ("wechat", WECHAT_PATTERN),
)


def normalize(text: str) -> str:
    """全角转半角（含全角数字与＠），便于统一匹配。"""
    return unicodedata.normalize("NFKC", text)


def find_contact_info(text: str) -> list[dict[str, object]]:
    """返回命中片段列表：[{"kind": "phone", "start": 0, "end": 11, "sample": "..."}]。"""
    if not text:
        return []
    normalized = normalize(text)
    hits: list[dict[str, object]] = []
    for kind, pattern in CHECKS:
        for match in pattern.finditer(normalized):
            hits.append(
                {
                    "kind": kind,
                    "start": match.start(),
                    "end": match.end(),
                    "sample": match.group(0),
                }
            )
    hits.sort(key=lambda item: int(item["start"]))
    return hits


def detected_kinds(text: str) -> list[str]:
    kinds: list[str] = []
    for hit in find_contact_info(text):
        kind = str(hit["kind"])
        if kind not in kinds:
            kinds.append(kind)
    return kinds

