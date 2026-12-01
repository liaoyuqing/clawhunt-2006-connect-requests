"""AC1/AC2/AC3：创建对接请求的四类拒绝 + 正常创建（服务层）。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from clawhunt_connect.context import resolve_member
from clawhunt_connect.errors import (
    ContactInfoDetected,
    DailyLimitExceeded,
    DuplicateOpenRequest,
    MemberNotVerified,
    MessageTooLong,
    SelfCompanyForbidden,
    TargetItemNotFound,
    TargetNotAccepting,
)
from clawhunt_connect.models import (
    ConnectRequest,
    ConnectRequestStatus,
    DomainEventLog,
    StaffNotification,
)
from clawhunt_connect.service import create_connect_request, day_window


def test_create_success_emits_event_and_notifies_manager(seed, member_ctx) -> None:
    row = create_connect_request(seed.session, member_ctx, seed.open_item.id, "想了解贵司的仓储资源")
    seed.session.commit()

    assert row.status is ConnectRequestStatus.PENDING
    assert row.requester_company_id == seed.buyer_company
    assert row.requester_contact_id == seed.buyer_contact
    assert row.target_item_id == seed.open_item.id
    assert row.created_by == seed.buyer_contact

    events = seed.session.execute(
        select(DomainEventLog).where(DomainEventLog.event_name == "connect_request.created")
    ).scalars().all()
    assert len(events) == 1
    assert events[0].aggregate_id == row.id

    notes = seed.session.execute(
        select(StaffNotification).where(StaffNotification.kind == "connect_request.created")
    ).scalars().all()
    assert len(notes) == 1
    assert notes[0].staff_id == seed.manager_staff


def test_self_company_item_rejected(seed, member_ctx) -> None:
    with pytest.raises(SelfCompanyForbidden) as exc:
        create_connect_request(seed.session, member_ctx, seed.own_item.id, "自荐")
    assert exc.value.code == "connect_request.self_company_forbidden"
    assert exc.value.http_status == 403


def test_target_not_accepting_rejected(seed, member_ctx) -> None:
    with pytest.raises(TargetNotAccepting) as exc:
        create_connect_request(seed.session, member_ctx, seed.paused_item.id, "想了解贵司资源")
    assert exc.value.code == "connect_request.target_not_accepting"
    assert exc.value.http_status == 409


def test_duplicate_open_request_rejected(seed, member_ctx) -> None:
    create_connect_request(seed.session, member_ctx, seed.open_item.id, "第一条")
    seed.session.commit()
    with pytest.raises(DuplicateOpenRequest) as exc:
        create_connect_request(seed.session, member_ctx, seed.open_item.id, "第二条")
    assert exc.value.code == "connect_request.duplicate_open_request"
    assert exc.value.http_status == 412


def test_duplicate_allowed_after_previous_request_declined(seed, member_ctx, staff_ctx) -> None:
    from clawhunt_connect.service import decline_connect_request

    first = create_connect_request(seed.session, member_ctx, seed.open_item.id, "第一条")
    seed.session.commit()
    decline_connect_request(seed.session, staff_ctx, first.id, "暂无匹配资源")
    seed.session.commit()

    second = create_connect_request(seed.session, member_ctx, seed.open_item.id, "再次申请")
    seed.session.commit()
    assert second.id != first.id
    assert second.status is ConnectRequestStatus.PENDING


def test_partial_unique_index_blocks_second_open_row(seed, member_ctx) -> None:
    """数据库层兜底：绕过服务层直接插两条未结束请求会被唯一索引拦住。"""
    from sqlalchemy.exc import IntegrityError

    create_connect_request(seed.session, member_ctx, seed.open_item.id, "第一条")
    seed.session.commit()
    duplicate = ConnectRequest(
        org_id=member_ctx.org_id,
        site_id=member_ctx.site_id,
        requester_company_id=member_ctx.company_id,
        requester_contact_id=member_ctx.contact_id,
        target_item_id=seed.open_item.id,
        message="绕过服务层",
    )
    seed.session.add(duplicate)
    with pytest.raises(IntegrityError):
        seed.session.flush()
    seed.session.rollback()


@pytest.mark.parametrize(
    "message",
    [
        "请打 13800138000",
        "联系 buyer.demo@example.com",
        "邮箱 buyer.demo+tag@mail.example.com",
        "微信：demo_helper01",
    ],
)
def test_message_with_contact_info_rejected_422(seed, member_ctx, message: str) -> None:
    with pytest.raises(ContactInfoDetected) as exc:
        create_connect_request(seed.session, member_ctx, seed.open_item.id, message)
    assert exc.value.code == "connect_request.contact_info_detected"
    assert exc.value.http_status == 422
    assert exc.value.details["detected"]


def test_message_too_long_rejected_422(seed, member_ctx) -> None:
    with pytest.raises(MessageTooLong) as exc:
        create_connect_request(seed.session, member_ctx, seed.open_item.id, "资" * 201)
    assert exc.value.http_status == 422


def test_message_exactly_200_chars_accepted(seed, member_ctx) -> None:
    row = create_connect_request(seed.session, member_ctx, seed.open_item.id, "资" * 200)
    seed.session.commit()
    assert len(row.message) == 200


def test_unverified_member_rejected(seed) -> None:
    ctx = resolve_member(seed.session, seed.tokens["unverified"])
    with pytest.raises(MemberNotVerified) as exc:
        create_connect_request(seed.session, ctx, seed.open_item.id, "想对接")
    assert exc.value.http_status == 403


def test_unlisted_target_rejected(seed, member_ctx) -> None:
    with pytest.raises(TargetItemNotFound):
        create_connect_request(seed.session, member_ctx, seed.unlisted_item.id, "想对接")


def test_unknown_target_rejected(seed, member_ctx) -> None:
    with pytest.raises(TargetItemNotFound):
        create_connect_request(seed.session, member_ctx, uuid.uuid4(), "想对接")


def test_daily_limit_allows_ten_then_rejects_eleventh(seed, member_ctx) -> None:
    from clawhunt_connect.models import ConnectTargetItem

    items = []
    for index in range(11):
        item = ConnectTargetItem(
            id=uuid.uuid4(),
            org_id=member_ctx.org_id,
            site_id=member_ctx.site_id,
            owner_company_id=seed.seller_company,
            owner_contact_id=seed.seller_contact,
            member_manager_staff_id=seed.manager_staff,
            title=f"配额测试条目 {index}",
        )
        seed.session.add(item)
        items.append(item)
    seed.session.commit()

    for item in items[:10]:
        create_connect_request(seed.session, member_ctx, item.id, "批量咨询")
    seed.session.commit()

    with pytest.raises(DailyLimitExceeded) as exc:
        create_connect_request(seed.session, member_ctx, items[10].id, "第十一条")
    assert exc.value.http_status == 429
    assert exc.value.details["limit"] == 10
    assert exc.value.details["used"] == 10


def test_daily_limit_counts_previous_day_rows(seed, member_ctx) -> None:
    window = day_window()
    seeded = ConnectRequest(
        org_id=member_ctx.org_id,
        site_id=member_ctx.site_id,
        requester_company_id=member_ctx.company_id,
        requester_contact_id=member_ctx.contact_id,
        target_item_id=seed.paused_item.id,
        message="昨日的请求",
        status=ConnectRequestStatus.DECLINED,
        decline_reason="历史数据",
        created_at=window.start - timedelta(hours=1),
    )
    seed.session.add(seeded)
    seed.session.commit()

    row = create_connect_request(seed.session, member_ctx, seed.open_item.id, "今日第一条")
    assert row.status is ConnectRequestStatus.PENDING


def test_other_org_contact_cannot_see_target(seed, member_ctx) -> None:
    """跨 org 的条目不可见，按不存在处理。"""
    from clawhunt_connect.models import ConnectTargetItem

    foreign = ConnectTargetItem(
        id=uuid.uuid4(),
        org_id=seed.other_org_id,
        site_id=seed.site_id,
        owner_company_id=seed.seller_company,
        owner_contact_id=seed.seller_contact,
        member_manager_staff_id=seed.other_org_staff,
        title="外部 org 条目",
    )
    seed.session.add(foreign)
    seed.session.commit()
    with pytest.raises(TargetItemNotFound):
        create_connect_request(seed.session, member_ctx, foreign.id, "越权尝试")

