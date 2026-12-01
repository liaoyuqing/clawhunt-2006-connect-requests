"""样例数据：全部为虚构机构与虚构联系人，供测试与本地演示使用。

数据特征：
- 4 家虚构会员企业：两家已认证可发起、一家目标暂停对接、一家未认证；
- 4 个虚构对接条目：可对接、暂停对接、自家条目、已下架；
- 1 名会员经理（目标条目的负责员工）与 1 名他 org 员工；
- 令牌明文只在返回值里出现一次，库里只存 sha256 摘要。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from .context import hash_token
from .models import (
    AccessToken,
    ConnectTargetItem,
    MemberCompany,
    MemberContact,
    PrincipalKind,
    StaffRole,
    StaffUser,
)

DEMO_ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
DEMO_SITE_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")
OTHER_ORG_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")


@dataclass
class DemoData:
    """样例数据的句柄集合。"""

    session: Session
    org_id: uuid.UUID
    site_id: uuid.UUID
    other_org_id: uuid.UUID

    buyer_company: uuid.UUID
    seller_company: uuid.UUID
    paused_company: uuid.UUID
    unverified_company: uuid.UUID

    buyer_contact: uuid.UUID
    seller_contact: uuid.UUID
    paused_contact: uuid.UUID
    unverified_contact: uuid.UUID

    manager_staff: uuid.UUID
    other_org_staff: uuid.UUID

    open_item: ConnectTargetItem | None = None
    paused_item: ConnectTargetItem | None = None
    own_item: ConnectTargetItem | None = None
    unlisted_item: ConnectTargetItem | None = None

    tokens: dict[str, str] = field(default_factory=dict)


def _token(
    session: Session,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    kind: PrincipalKind,
    principal_id: uuid.UUID,
) -> str:
    raw = f"demo-{uuid.uuid4()}"
    session.add(
        AccessToken(
            org_id=org_id,
            site_id=site_id,
            principal_kind=kind,
            principal_id=principal_id,
            token_hash=hash_token(raw),
        )
    )
    return raw


def _item(
    data: DemoData,
    company_id: uuid.UUID,
    contact_id: uuid.UUID,
    title: str,
    accepting: bool,
    *,
    listed: bool = True,
) -> ConnectTargetItem:
    item = ConnectTargetItem(
        id=uuid.uuid4(),
        org_id=data.org_id,
        site_id=data.site_id,
        owner_company_id=company_id,
        owner_contact_id=contact_id,
        member_manager_staff_id=data.manager_staff,
        title=title,
        accepting_connect=accepting,
        is_listed=listed,
    )
    data.session.add(item)
    return item


def seed_fictional_data(session: Session) -> DemoData:
    """写入样例数据并 flush（不提交），返回句柄集合。"""
    data = DemoData(
        session=session,
        org_id=DEMO_ORG_ID,
        site_id=DEMO_SITE_ID,
        other_org_id=OTHER_ORG_ID,
        buyer_company=uuid.UUID("aaaaaaa1-0000-4000-8000-000000000001"),
        seller_company=uuid.UUID("aaaaaaa1-0000-4000-8000-000000000002"),
        paused_company=uuid.UUID("aaaaaaa1-0000-4000-8000-000000000003"),
        unverified_company=uuid.UUID("aaaaaaa1-0000-4000-8000-000000000004"),
        buyer_contact=uuid.UUID("bbbbbbb1-0000-4000-8000-000000000001"),
        seller_contact=uuid.UUID("bbbbbbb1-0000-4000-8000-000000000002"),
        paused_contact=uuid.UUID("bbbbbbb1-0000-4000-8000-000000000003"),
        unverified_contact=uuid.UUID("bbbbbbb1-0000-4000-8000-000000000004"),
        manager_staff=uuid.UUID("ccccccc1-0000-4000-8000-000000000001"),
        other_org_staff=uuid.UUID("ccccccc1-0000-4000-8000-000000000002"),
    )

    session.add_all(
        [
            MemberCompany(
                id=data.buyer_company,
                org_id=data.org_id,
                site_id=data.site_id,
                display_name="会员企业甲（虚构）",
                verified=True,
            ),
            MemberCompany(
                id=data.seller_company,
                org_id=data.org_id,
                site_id=data.site_id,
                display_name="会员企业乙（虚构）",
                verified=True,
            ),
            MemberCompany(
                id=data.paused_company,
                org_id=data.org_id,
                site_id=data.site_id,
                display_name="会员企业丙（虚构）",
                verified=True,
            ),
            MemberCompany(
                id=data.unverified_company,
                org_id=data.org_id,
                site_id=data.site_id,
                display_name="会员企业丁（虚构）",
                verified=False,
            ),
            MemberContact(
                id=data.buyer_contact,
                org_id=data.org_id,
                site_id=data.site_id,
                company_id=data.buyer_company,
                display_name="联系人甲",
            ),
            MemberContact(
                id=data.seller_contact,
                org_id=data.org_id,
                site_id=data.site_id,
                company_id=data.seller_company,
                display_name="联系人乙",
            ),
            MemberContact(
                id=data.paused_contact,
                org_id=data.org_id,
                site_id=data.site_id,
                company_id=data.paused_company,
                display_name="联系人丙",
            ),
            MemberContact(
                id=data.unverified_contact,
                org_id=data.org_id,
                site_id=data.site_id,
                company_id=data.unverified_company,
                display_name="联系人丁",
            ),
            StaffUser(
                id=data.manager_staff,
                org_id=data.org_id,
                display_name="会员经理甲",
                role=StaffRole.MEMBER_MANAGER,
            ),
            StaffUser(
                id=data.other_org_staff,
                org_id=data.other_org_id,
                display_name="会员经理乙",
                role=StaffRole.STAFF,
            ),
        ]
    )
    session.flush()

    data.open_item = _item(data, data.seller_company, data.seller_contact, "可对接条目（虚构）", True)
    data.paused_item = _item(data, data.paused_company, data.paused_contact, "暂停对接条目（虚构）", False)
    data.own_item = _item(data, data.buyer_company, data.buyer_contact, "自家条目（虚构）", True)
    data.unlisted_item = _item(
        data, data.seller_company, data.seller_contact, "已下架条目（虚构）", True, listed=False
    )
    session.flush()

    for key, contact_id in (
        ("buyer", data.buyer_contact),
        ("seller", data.seller_contact),
        ("paused", data.paused_contact),
        ("unverified", data.unverified_contact),
    ):
        data.tokens[key] = _token(session, data.org_id, data.site_id, PrincipalKind.MEMBER, contact_id)
    data.tokens["manager"] = _token(
        session, data.org_id, data.site_id, PrincipalKind.STAFF, data.manager_staff
    )
    data.tokens["other_org"] = _token(
        session, data.other_org_id, data.site_id, PrincipalKind.STAFF, data.other_org_staff
    )
    session.flush()
    return data
