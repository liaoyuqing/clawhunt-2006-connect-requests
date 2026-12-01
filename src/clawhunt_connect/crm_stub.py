"""S2-CRM 接口桩：商机同步。真实 CRM 未上线，本单只定义协议并落本地表。"""

from __future__ import annotations

import dataclasses
import uuid
from typing import Protocol

from .models import Opportunity


@dataclasses.dataclass(frozen=True)
class CrmOpportunityPayload:
    external_id: uuid.UUID
    org_id: uuid.UUID
    site_id: uuid.UUID
    origin: str
    name: str
    source_item_id: uuid.UUID
    requester_company_id: uuid.UUID
    owner_company_id: uuid.UUID
    owner_staff_id: uuid.UUID
    stage: str
    amount_cents: int | None


class CrmGateway(Protocol):
    """对接点：S2-CRM 商机写入接口。"""

    def upsert_opportunity(self, payload: CrmOpportunityPayload) -> str:
        ...


class LocalCrmStub:
    """默认实现：不发网络请求，只回写一个可核对的引用串。"""

    def __init__(self) -> None:
        self.calls: list[CrmOpportunityPayload] = []

    def upsert_opportunity(self, payload: CrmOpportunityPayload) -> str:
        self.calls.append(payload)
        return f"crm-stub:{payload.external_id}"


def payload_from_opportunity(row: Opportunity) -> CrmOpportunityPayload:
    return CrmOpportunityPayload(
        external_id=row.id,
        org_id=row.org_id,
        site_id=row.site_id,
        origin=row.origin,
        name=row.name,
        source_item_id=row.source_item_id,
        requester_company_id=row.requester_company_id,
        owner_company_id=row.owner_company_id,
        owner_staff_id=row.owner_staff_id,
        stage=row.stage,
        amount_cents=row.amount_cents,
    )

crm_gateway: CrmGateway = LocalCrmStub()

