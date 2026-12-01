"""领域事件：写入外发表并生成站内通知（不直接调用外部系统）。"""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.orm import Session

from .models import DomainEventLog, StaffNotification


def emit_event(
    session: Session,
    *,
    org_id: uuid.UUID,
    event_name: str,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    payload: dict[str, Any],
) -> DomainEventLog:
    row = DomainEventLog(
        org_id=org_id,
        event_name=event_name,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload=json.dumps(payload, ensure_ascii=False, sort_keys=True),
    )
    session.add(row)
    return row


def notify_staff(
    session: Session,
    *,
    org_id: uuid.UUID,
    staff_id: uuid.UUID,
    kind: str,
    title: str,
    body: str,
    reference_id: uuid.UUID | None = None,
) -> StaffNotification:
    row = StaffNotification(
        org_id=org_id,
        staff_id=staff_id,
        kind=kind,
        title=title,
        body=body,
        reference_id=reference_id,
    )
    session.add(row)
    return row

