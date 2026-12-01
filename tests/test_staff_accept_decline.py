"""AC4：员工受理 accept 生成 origin=member_initiated 商机、请求转 converted；decline 原因必填。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from clawhunt_connect.crm_stub import crm_gateway
from clawhunt_connect.errors import (
    DeclineReasonRequired,
    RequestNotFound,
    RequestNotOpen,
)
from clawhunt_connect.models import (
    ConnectRequestStatus,
    DomainEventLog,
    Opportunity,
)
from clawhunt_connect.service import (
    accept_connect_request,
    create_connect_request,
    decline_connect_request,
    list_connect_requests,
)


def test_accept_creates_member_initiated_opportunity(seed, member_ctx, staff_ctx) -> None:
    if hasattr(crm_gateway, "calls"):
        crm_gateway.calls.clear()
    created = create_connect_request(seed.session, member_ctx, seed.open_item.id, "想了解仓储资源")
    seed.session.commit()

    row, opportunity = accept_connect_request(seed.session, staff_ctx, created.id)
    seed.session.commit()

    assert row.status is ConnectRequestStatus.CONVERTED
    assert row.opportunity_id == opportunity.id
    assert row.handler_staff_id == seed.manager_staff
    assert row.handled_at is not None

    assert opportunity.origin == "member_initiated"
    assert opportunity.connect_request_id == created.id
    assert opportunity.source_item_id == seed.open_item.id
    assert opportunity.requester_company_id == seed.buyer_company
    assert opportunity.owner_company_id == seed.seller_company
    assert opportunity.stage == "new"

    stored = seed.session.execute(
        select(Opportunity).where(Opportunity.connect_request_id == created.id)
    ).scalar_one()
    assert stored.origin == "member_initiated"

    events = seed.session.execute(
        select(DomainEventLog.event_name).where(
            DomainEventLog.event_name.in_(["connect_request.converted", "opportunity.created"])
        )
    ).scalars().all()
    assert sorted(events) == ["connect_request.converted", "opportunity.created"]
    if hasattr(crm_gateway, "calls"):
        assert len(crm_gateway.calls) == 1
        assert crm_gateway.calls[0].origin == "member_initiated"


def test_accept_twice_rejected(seed, member_ctx, staff_ctx) -> None:
    created = create_connect_request(seed.session, member_ctx, seed.open_item.id, "想了解")
    seed.session.commit()
    accept_connect_request(seed.session, staff_ctx, created.id)
    seed.session.commit()

    with pytest.raises(RequestNotOpen) as exc:
        accept_connect_request(seed.session, staff_ctx, created.id)
    assert exc.value.code == "connect_request.not_open"
    assert exc.value.http_status == 409


def test_decline_requires_reason(seed, member_ctx, staff_ctx) -> None:
    created = create_connect_request(seed.session, member_ctx, seed.open_item.id, "想了解")
    seed.session.commit()

    with pytest.raises(DeclineReasonRequired) as exc:
        decline_connect_request(seed.session, staff_ctx, created.id, "   ")
    assert exc.value.code == "connect_request.decline_reason_required"
    assert exc.value.http_status == 422


def test_decline_sets_status_and_reason(seed, member_ctx, staff_ctx) -> None:
    created = create_connect_request(seed.session, member_ctx, seed.open_item.id, "想了解")
    seed.session.commit()
    row = decline_connect_request(seed.session, staff_ctx, created.id, "当前档期不匹配")
    seed.session.commit()
    assert row.status is ConnectRequestStatus.DECLINED
    assert row.decline_reason == "当前档期不匹配"
    assert row.opportunity_id is None


def test_staff_cannot_touch_other_org_request(seed, member_ctx, staff_ctx) -> None:
    from clawhunt_connect.context import resolve_staff

    created = create_connect_request(seed.session, member_ctx, seed.open_item.id, "想了解")
    seed.session.commit()
    outsider = resolve_staff(seed.session, seed.tokens["other_org"])
    with pytest.raises(RequestNotFound) as exc:
        accept_connect_request(seed.session, outsider, created.id)
    assert exc.value.http_status == 404


def test_list_filters_by_status(seed, member_ctx, staff_ctx) -> None:
    first = create_connect_request(seed.session, member_ctx, seed.open_item.id, "第一条")
    seed.session.commit()
    accept_connect_request(seed.session, staff_ctx, first.id)
    seed.session.commit()

    converted, total_converted = list_connect_requests(
        seed.session, staff_ctx, status=ConnectRequestStatus.CONVERTED
    )
    assert total_converted == 1
    assert converted[0].id == first.id

    pending, total_pending = list_connect_requests(
        seed.session, staff_ctx, status=ConnectRequestStatus.PENDING
    )
    assert total_pending == 0
    assert pending == []

