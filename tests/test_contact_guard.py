"""留言联系方式检测：单元级，正例命中、反例不误伤。"""

from __future__ import annotations

import pytest

from clawhunt_connect.contact_guard import detected_kinds, find_contact_info


@pytest.mark.parametrize(
    "text",
    [
        "请打 13800138000 找我",
        "电话13800138000",
        "手机：138-0013-8000",
        "手机 138 0013 8000",
        "+8613800138000 可加",
        "0086 13800138000",
        "１３８００１３８０００",
        "联系 buyer.demo@example.com",
        "邮箱 buyer.demo+tag@mail.example.com",
        "buyer_demo%tag@sub.example.com.cn",
        "微信：demo_helper01",
        "wxid_demohelper01",
        "vx：demohelper02",
    ],
)
def test_contact_info_detected(text: str) -> None:
    assert detected_kinds(text), f"应命中联系信息：{text}"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "我们想了解贵司的仓储资源，方便时回复。",
        "预算区间 3000-5000 元，Q3 前落地",
        "团队规模 20 人，年营收 800 万元",
        "2026 年 12 月 3 日可面谈",
        "订单号 20261203001 已提交",
        "联系人：张经理（虚构）",
        "需要 A 类仓储与 B 类干线运输",
        "邮箱是 mail.example.com 这个域名下的公共邮箱",
    ],
)
def test_plain_business_text_not_flagged(text: str) -> None:
    assert detected_kinds(text) == [], f"不应命中：{text}"


def test_hits_carry_kind_and_span() -> None:
    hits = find_contact_info("请发 buyer.demo@example.com 或打 13800138000")
    assert [hit["kind"] for hit in hits] == ["email", "phone"]
    assert hits[0]["start"] < hits[1]["start"]


def test_message_boundary_at_200_chars() -> None:
    ok = "资" * 200
    too_long = "资" * 201
    assert detected_kinds(ok) == []
    assert detected_kinds(too_long) == []

