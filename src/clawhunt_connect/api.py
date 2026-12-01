"""HTTP 接口层：员工工作台受理接口 + 小程序端对接入口（对接点）。"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from . import service
from .context import MemberContext, StaffContext, resolve_member, resolve_staff
from .db import get_session
from .models import ConnectRequest, ConnectRequestStatus
from .schemas import (
    AcceptResultOut,
    ConnectRequestListOut,
    ConnectRequestOut,
    CreateConnectRequestIn,
    DeclineConnectRequestIn,
    OpportunityOut,
)

member_router = APIRouter(prefix="/api/mp", tags=["mini-program"])
staff_router = APIRouter(prefix="/api/sd", tags=["staff-desk"])


def _bearer(authorization: str | None) -> str:
    token = (authorization or "").strip()
    if token.lower().startswith("bearer "):
        return token[7:].strip()
    return token


def member_dependency(
    session: Annotated[Session, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> MemberContext:
    return resolve_member(session, _bearer(authorization))


def staff_dependency(
    session: Annotated[Session, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> StaffContext:
    return resolve_staff(session, _bearer(authorization))


def _present(session: Session, row: ConnectRequest) -> ConnectRequestOut:
    names = service.company_display_names(session, [row.requester_company_id])
    out = ConnectRequestOut.model_validate(row)
    out.requester_company_name = names.get(row.requester_company_id)
    return out


@member_router.post(
    "/connect-requests",
    response_model=ConnectRequestOut,
    status_code=201,
    summary="小程序「我想对接」：创建对接请求",
)
def create_connect_request_endpoint(
    payload: CreateConnectRequestIn,
    member: Annotated[MemberContext, Depends(member_dependency)],
    session: Annotated[Session, Depends(get_session)],
) -> ConnectRequestOut:
    """对接点：S3-MINI 会员小程序 v1 的「我想对接」按钮调用。"""
    row = service.create_connect_request(session, member, payload.target_item_id, payload.message)
    session.commit()
    session.refresh(row)
    return _present(session, row)


@staff_router.get(
    "/connect-requests",
    response_model=ConnectRequestListOut,
    summary="员工：对接请求列表",
)
def list_connect_requests_endpoint(
    staff: Annotated[StaffContext, Depends(staff_dependency)],
    session: Annotated[Session, Depends(get_session)],
    status: Annotated[ConnectRequestStatus | None, Query()] = None,
    target_item_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConnectRequestListOut:
    rows, total = service.list_connect_requests(
        session, staff, status=status, target_item_id=target_item_id, limit=limit, offset=offset
    )
    return ConnectRequestListOut(
        items=[_present(session, row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@staff_router.post(
    "/connect-requests/{request_id}/accept",
    response_model=AcceptResultOut,
    summary="员工：受理对接请求并生成商机",
)
def accept_connect_request_endpoint(
    request_id: uuid.UUID,
    staff: Annotated[StaffContext, Depends(staff_dependency)],
    session: Annotated[Session, Depends(get_session)],
) -> AcceptResultOut:
    row, opportunity = service.accept_connect_request(session, staff, request_id)
    session.commit()
    session.refresh(row)
    session.refresh(opportunity)
    return AcceptResultOut(
        request=_present(session, row),
        opportunity=OpportunityOut.model_validate(opportunity),
    )


@staff_router.post(
    "/connect-requests/{request_id}/decline",
    response_model=ConnectRequestOut,
    summary="员工：拒绝对接请求（原因必填）",
)
def decline_connect_request_endpoint(
    request_id: uuid.UUID,
    payload: DeclineConnectRequestIn,
    staff: Annotated[StaffContext, Depends(staff_dependency)],
    session: Annotated[Session, Depends(get_session)],
) -> ConnectRequestOut:
    row = service.decline_connect_request(session, staff, request_id, payload.reason)
    session.commit()
    session.refresh(row)
    return _present(session, row)

