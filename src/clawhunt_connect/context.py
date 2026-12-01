"""调用方上下文：会员（小程序端）与员工（工作台端）。"""

from __future__ import annotations

import dataclasses
import hashlib
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .errors import MemberAuthFailed, MemberNotVerified, StaffAuthFailed
from .models import AccessToken, MemberCompany, MemberContact, PrincipalKind, StaffUser


@dataclasses.dataclass(frozen=True)
class MemberContext:
    """小程序端会员上下文（由 S3-MINI 网关注入，本单用库内令牌解析）。"""

    org_id: uuid.UUID
    site_id: uuid.UUID
    contact_id: uuid.UUID
    company_id: uuid.UUID
    company_verified: bool


@dataclasses.dataclass(frozen=True)
class StaffContext:
    """员工工作台上下文。"""

    org_id: uuid.UUID
    staff_id: uuid.UUID
    role: str
    is_active: bool


def hash_token(raw_token: str) -> str:
    """令牌只存哈希，库中不落明文。"""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _lookup_token(session: Session, raw_token: str):
    digest = hash_token(raw_token)
    stmt = select(AccessToken).where(AccessToken.token_hash == digest)
    token = session.execute(stmt).scalar_one_or_none()
    if token is None or token.revoked_at is not None:
        return None
    if token.expires_at is not None and token.expires_at <= datetime.now(timezone.utc):
        return None
    return token


def resolve_member(session: Session, raw_token: str) -> MemberContext:
    if not raw_token:
        raise MemberAuthFailed("缺少会员访问令牌")
    token = _lookup_token(session, raw_token)
    if token is None or token.principal_kind != PrincipalKind.MEMBER:
        raise MemberAuthFailed()
    contact = session.get(MemberContact, token.principal_id)
    if contact is None or not contact.is_active:
        raise MemberAuthFailed("会员联系人已停用")
    company = session.get(MemberCompany, contact.company_id)
    if company is None:
        raise MemberNotVerified()
    return MemberContext(
        org_id=token.org_id,
        site_id=token.site_id,
        contact_id=contact.id,
        company_id=company.id,
        company_verified=bool(company.verified),
    )


def resolve_staff(session: Session, raw_token: str) -> StaffContext:
    if not raw_token:
        raise StaffAuthFailed("缺少员工访问令牌")
    token = _lookup_token(session, raw_token)
    if token is None or token.principal_kind != PrincipalKind.STAFF:
        raise StaffAuthFailed()
    staff = session.get(StaffUser, token.principal_id)
    if staff is None or not staff.is_active:
        raise StaffAuthFailed("员工账号已停用")
    return StaffContext(
        org_id=token.org_id,
        staff_id=staff.id,
        role=staff.role.value,
        is_active=bool(staff.is_active),
    )

