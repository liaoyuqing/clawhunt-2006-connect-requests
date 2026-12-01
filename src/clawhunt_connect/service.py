"""领域服务：create_connect_request 与员工受理（accept / decline）。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .contact_guard import detected_kinds
from .context import MemberContext, StaffContext
from .crm_stub import crm_gateway, payload_from_opportunity
from .errors import (
    ContactInfoDetected,
    DailyLimitExceeded,
    DeclineReasonRequired,
    DuplicateOpenRequest,
    MemberNotVerified,
    MessageTooLong,
    RequestNotOpen,
    RequestNotFound,
    SelfCompanyForbidden,
    TargetItemNotFound,
    TargetNotAccepting,
)
from .events import emit_event, notify_staff
from .models import (
    ConnectRequest,
    ConnectRequestStatus,
    ConnectTargetItem,
    MemberCompany,
    Opportunity,
)
from .settings import get_settings

MESSAGE_MAX_CHARS = 200
DAILY_LIMIT_PER_CONTACT = 10
OPPORTUNITY_ORIGIN_MEMBER_INITIATED = "member_initiated"


@dataclass(frozen=True)
class DayWindow:
    start: datetime
    end: datetime


def _tz():
    try:
        return ZoneInfo(get_settings().timezone)
    except Exception:
        return timezone.utc


def day_window(now: datetime | None = None) -> DayWindow:
    """按配置时区切出「今天」，用于每日配额；库内时间统一存 UTC。"""
    tz = _tz()
    moment = (now or datetime.now(tz)).astimezone(tz)
    start_local = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    end_local = start_local + timedelta(days=1)
    return DayWindow(start=start_local.astimezone(timezone.utc), end=end_local.astimezone(timezone.utc))


def _validate_message(message: str) -> str:
    text = (message or "").strip()
    if len(text) > MESSAGE_MAX_CHARS:
        raise MessageTooLong(
            details={"max_chars": MESSAGE_MAX_CHARS, "actual_chars": len(text)},
        )
    kinds = detected_kinds(text)
    if kinds:
        raise ContactInfoDetected(
            details={"detected": kinds},
        )
    return text


def _load_target_item(session: Session, member_ctx: MemberContext, item_id: uuid.UUID) -> ConnectTargetItem:
    stmt = select(ConnectTargetItem).where(
        ConnectTargetItem.id == item_id,
        ConnectTargetItem.org_id == member_ctx.org_id,
        ConnectTargetItem.site_id == member_ctx.site_id,
        ConnectTargetItem.is_listed.is_(True),
    )
    item = session.execute(stmt).scalar_one_or_none()
    if item is None:
        raise TargetItemNotFound(details={"target_item_id": str(item_id)})
    return item


def _count_open_requests(
    session: Session, contact_id: uuid.UUID, item_id: uuid.UUID
) -> int:
    stmt = select(func.count(ConnectRequest.id)).where(
        ConnectRequest.requester_contact_id == contact_id,
        ConnectRequest.target_item_id == item_id,
        ConnectRequest.status.in_(ConnectRequestStatus.open_statuses()),
        ConnectRequest.deleted_at.is_(None),
    )
    return int(session.execute(stmt).scalar_one())


def _count_today_requests(session: Session, contact_id: uuid.UUID, window: DayWindow) -> int:
    stmt = select(func.count(ConnectRequest.id)).where(
        ConnectRequest.requester_contact_id == contact_id,
        ConnectRequest.created_at >= window.start,
        ConnectRequest.created_at < window.end,
        ConnectRequest.deleted_at.is_(None),
    )
    return int(session.execute(stmt).scalar_one())


def create_connect_request(
    session: Session,
    member_ctx: MemberContext,
    item_id: uuid.UUID,
    message: str,
    *,
    now: datetime | None = None,
) -> ConnectRequest:
    """小程序「我想对接」的服务函数。

    拒绝顺序（每类都有独立 error code 与 HTTP 状态）：
      1. 未认证会员            -> member_not_verified / 403
      2. 留言超 200 字         -> message_too_long / 422
      3. 留言含手机号等联系信息 -> contact_info_detected / 422
      4. 条目不存在或已下架     -> target_item_not_found / 404
      5. 自己企业的条目         -> self_company_forbidden / 403
      6. 目标暂不接受对接       -> target_not_accepting / 409
      7. 同条目已有未结束请求   -> duplicate_open_request / 412
      8. 联系人当日超 10 条     -> daily_limit_exceeded / 429
    """
    if not member_ctx.company_verified:
        raise MemberNotVerified()

    text = _validate_message(message)

    # 锁住目标条目行，保证「同条目唯一未结束请求」在并发下也成立。
    item = _load_target_item(session, member_ctx, item_id)
    session.execute(
        select(ConnectTargetItem.id)
        .where(ConnectTargetItem.id == item_id)
        .with_for_update()
    )

    if item.owner_company_id == member_ctx.company_id:
        raise SelfCompanyForbidden(
            details={"target_item_id": str(item_id), "company_id": str(member_ctx.company_id)},
        )

    if not item.accepting_connect:
        raise TargetNotAccepting(details={"target_item_id": str(item_id)})

    if _count_open_requests(session, member_ctx.contact_id, item_id) > 0:
        raise DuplicateOpenRequest(details={"target_item_id": str(item_id)})

    window = day_window(now)
    used = _count_today_requests(session, member_ctx.contact_id, window)
    limit = get_settings().daily_limit_per_contact
    if used >= limit:
        raise DailyLimitExceeded(
            details={"limit": limit, "used": used, "window_start": window.start.isoformat()},
        )

    row = ConnectRequest(
        org_id=member_ctx.org_id,
        site_id=member_ctx.site_id,
        requester_company_id=member_ctx.company_id,
        requester_contact_id=member_ctx.contact_id,
        target_item_id=item.id,
        message=text,
        status=ConnectRequestStatus.PENDING,
        created_by=member_ctx.contact_id,
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise DuplicateOpenRequest(
            "该条目已有一条未结束的对接请求（并发冲突）",
            details={"target_item_id": str(item_id)},
        ) from exc

    emit_event(
        session,
        org_id=row.org_id,
        event_name="connect_request.created",
        aggregate_type="connect_request",
        aggregate_id=row.id,
        payload={
            "connect_request_id": str(row.id),
            "target_item_id": str(row.target_item_id),
            "requester_company_id": str(row.requester_company_id),
            "status": row.status.value,
        },
    )
    notify_staff(
        session,
        org_id=row.org_id,
        staff_id=item.member_manager_staff_id,
        kind="connect_request.created",
        title="新的对接请求待受理",
        body="有一条新的对接请求等待受理，请在员工工作台查看。",
        reference_id=row.id,
    )
    return row


def _load_request_for_staff(
    session: Session, staff_ctx: StaffContext, request_id: uuid.UUID
) -> ConnectRequest:
    stmt = select(ConnectRequest).where(
        ConnectRequest.id == request_id,
        ConnectRequest.org_id == staff_ctx.org_id,
        ConnectRequest.deleted_at.is_(None),
    )
    row = session.execute(stmt).scalar_one_or_none()
    if row is None:
        raise RequestNotFound(details={"connect_request_id": str(request_id)})
    return row


def accept_connect_request(
    session: Session,
    staff_ctx: StaffContext,
    request_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> tuple[ConnectRequest, Opportunity]:
    """受理：生成 origin=member_initiated 的商机，并把请求置为 converted。"""
    row = session.execute(
        select(ConnectRequest)
        .where(ConnectRequest.id == request_id)
        .with_for_update()
    ).scalar_one_or_none()
    if row is None or row.org_id != staff_ctx.org_id or row.deleted_at is not None:
        raise RequestNotFound(details={"connect_request_id": str(request_id)})
    if not row.is_open():
        raise RequestNotOpen(details={"status": row.status.value})

    item = session.get(ConnectTargetItem, row.target_item_id)
    if item is None:
        raise TargetItemNotFound(details={"target_item_id": str(row.target_item_id)})

    opportunity = Opportunity(
        org_id=row.org_id,
        site_id=row.site_id,
        name=f"会员对接-{item.title}",
        origin=OPPORTUNITY_ORIGIN_MEMBER_INITIATED,
        source_item_id=item.id,
        connect_request_id=row.id,
        requester_company_id=row.requester_company_id,
        owner_company_id=item.owner_company_id,
        owner_staff_id=staff_ctx.staff_id,
        stage="new",
    )
    session.add(opportunity)
    session.flush()

    row.status = ConnectRequestStatus.CONVERTED
    row.opportunity_id = opportunity.id
    row.handler_staff_id = staff_ctx.staff_id
    row.handled_at = now or datetime.now(timezone.utc)
    session.flush()

    emit_event(
        session,
        org_id=row.org_id,
        event_name="connect_request.converted",
        aggregate_type="connect_request",
        aggregate_id=row.id,
        payload={
            "connect_request_id": str(row.id),
            "opportunity_id": str(opportunity.id),
            "opportunity_origin": opportunity.origin,
            "status": row.status.value,
        },
    )
    emit_event(
        session,
        org_id=row.org_id,
        event_name="opportunity.created",
        aggregate_type="opportunity",
        aggregate_id=opportunity.id,
        payload={
            "opportunity_id": str(opportunity.id),
            "origin": opportunity.origin,
            "connect_request_id": str(row.id),
        },
    )
    crm_gateway.upsert_opportunity(payload_from_opportunity(opportunity))
    return row, opportunity


def decline_connect_request(
    session: Session,
    staff_ctx: StaffContext,
    request_id: uuid.UUID,
    reason: str,
    *,
    now: datetime | None = None,
) -> ConnectRequest:
    """拒绝：原因必填（去掉空白后为空即 422）。"""
    text = (reason or "").strip()
    if not text:
        raise DeclineReasonRequired()
    if len(text) > MESSAGE_MAX_CHARS:
        raise MessageTooLong(
            details={"max_chars": MESSAGE_MAX_CHARS, "actual_chars": len(text)},
        )

    row = session.execute(
        select(ConnectRequest)
        .where(ConnectRequest.id == request_id)
        .with_for_update()
    ).scalar_one_or_none()
    if row is None or row.org_id != staff_ctx.org_id or row.deleted_at is not None:
        raise RequestNotFound(details={"connect_request_id": str(request_id)})
    if not row.is_open():
        raise RequestNotOpen(details={"status": row.status.value})

    row.status = ConnectRequestStatus.DECLINED
    row.decline_reason = text
    row.handler_staff_id = staff_ctx.staff_id
    row.handled_at = now or datetime.now(timezone.utc)
    session.flush()

  
    emit_event(
        session,
        org_id=row.org_id,
        event_name="connect_request.declined",
        aggregate_type="connect_request",
        aggregate_id=row.id,
        payload={
            "connect_request_id": str(row.id),
            "status": row.status.value,
            "reason_present": True,
        },
    )
    return row


def list_connect_requests(
    session: Session,
    staff_ctx: StaffContext,
    *,
    status: ConnectRequestStatus | None = None,
    target_item_id: uuid.UUID | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[ConnectRequest], int]:
    """员工列表：按 org 隔离，可按状态与条目过滤。"""
    base = select(ConnectRequest).where(
        ConnectRequest.org_id == staff_ctx.org_id,
        ConnectRequest.deleted_at.is_(None),
    )
    if status is not None:
        base = base.where(ConnectRequest.status == status)
    if target_item_id is not None:
        base = base.where(ConnectRequest.target_item_id == target_item_id)
    total = int(
        session.execute(
            select(func.count()).select_from(base.subquery())
        ).scalar_one()
    )
    rows = list(
        session.execute(
            base.order_by(ConnectRequest.created_at.desc(), ConnectRequest.id).limit(limit).offset(offset)
        )
        .scalars()
        .all()
    )
    return rows, total


def company_display_names(session: Session, company_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not company_ids:
        return {}
    rows = session.execute(
        select(MemberCompany.id, MemberCompany.display_name).where(MemberCompany.id.in_(company_ids))
    ).all()
    return {row[0]: row[1] for row in rows}

