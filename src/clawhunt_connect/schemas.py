"""请求/响应模型。响应体不包含任何联系方式字段。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from .models import ConnectRequestStatus


class CreateConnectRequestIn(BaseModel):
    target_item_id: uuid.UUID
    # 长度与内容校验在服务层做，保证 422 也带统一 error.code（而不是框架默认校验体）。
    message: str = Field(default="")


class DeclineConnectRequestIn(BaseModel):
    reason: str = Field(default="")


class ConnectRequestOut(BaseModel):
    """对外视图：只给企业名与状态，不给任何一方的电话/邮箱/微信。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: ConnectRequestStatus
    target_item_id: uuid.UUID
    requester_company_id: uuid.UUID
    requester_company_name: str | None = None
    message: str
    handler_staff_id: uuid.UUID | None = None
    decline_reason: str | None = None
    opportunity_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class ConnectRequestListOut(BaseModel):
    items: list[ConnectRequestOut]
    total: int
    limit: int
    offset: int


class OpportunityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    origin: str
    name: str
    source_item_id: uuid.UUID
    connect_request_id: uuid.UUID
    stage: str
    amount_cents: int | None = None
    created_at: datetime


class AcceptResultOut(BaseModel):
    request: ConnectRequestOut
    opportunity: OpportunityOut


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict = {}


class ErrorOut(BaseModel):
    error: ErrorBody

