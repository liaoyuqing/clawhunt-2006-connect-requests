"""对接请求：连接请求表、条目快照、商机、事件与通知。

Revision ID: 0001_connect_request
Revises:
Create Date: 2026-12-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_connect_request"
down_revision = None
branch_labels = None
depends_on = None

CONNECT_STATUS = ("pending", "matching", "converted", "declined", "withdrawn")
STAFF_ROLE = ("staff", "member_manager")
PRINCIPAL_KIND = ("member", "staff")


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    # pgvector 是本项目的标准扩展（PostgreSQL 16 + pgvector），确保实例上存在。
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # create_type=False：类型由下面的 create(checkfirst=True) 显式建，避免建表时重复 CREATE TYPE。
    conn_status = postgresql.ENUM(*CONNECT_STATUS, name="connect_request_status", create_type=False)
    staff_role = postgresql.ENUM(*STAFF_ROLE, name="staff_role", create_type=False)
    principal_kind = postgresql.ENUM(*PRINCIPAL_KIND, name="principal_kind", create_type=False)
    for enum_type in (conn_status, staff_role, principal_kind):
        enum_type.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "member_company",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_member_company_org_id", "member_company", ["org_id"])

    op.create_table(
        "member_contact",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("member_company.id"), nullable=False),
        sa.Column("display_name", sa.String(60), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_member_contact_org_id", "member_contact", ["org_id"])
    op.create_index("ix_member_contact_company_id", "member_contact", ["company_id"])

    op.create_table(
        "staff_user",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("display_name", sa.String(60), nullable=False),
        sa.Column("role", staff_role, nullable=False, server_default=sa.text("'staff'")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_staff_user_org_id", "staff_user", ["org_id"])

    op.create_table(
        "access_token",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("principal_kind", principal_kind, nullable=False),
        sa.Column("principal_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_access_token_org_id", "access_token", ["org_id"])

    op.create_table(
        "connect_target_item",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_contact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("member_manager_staff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("accepting_connect", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_listed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_connect_target_item_org_id", "connect_target_item", ["org_id"])
    op.create_index("ix_connect_target_item_owner_company_id", "connect_target_item", ["owner_company_id"])
    op.create_index(
        "ix_connect_target_item_member_manager_staff_id", "connect_target_item", ["member_manager_staff_id"]
    )

    op.create_table(
        "connect_request",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requester_company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requester_contact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("message", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("status", conn_status, nullable=False, server_default=sa.text("'pending'")),
        sa.Column("handler_staff_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("handled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decline_reason", sa.Text(), nullable=True),
        sa.Column("opportunity_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("char_length(message) <= 200", name="ck_connect_request_message_len"),
        sa.CheckConstraint(
            "status <> 'declined' OR (decline_reason IS NOT NULL AND char_length(btrim(decline_reason)) > 0)",
            name="ck_connect_request_declined_reason",
        ),
        sa.CheckConstraint(
            "status <> 'converted' OR opportunity_id IS NOT NULL",
            name="ck_connect_request_converted_opportunity",
        ),
    )
    op.create_index("ix_connect_request_org_id", "connect_request", ["org_id"])
    op.create_index("ix_connect_request_site_id", "connect_request", ["site_id"])
    op.create_index("ix_connect_request_requester_company_id", "connect_request", ["requester_company_id"])
    op.create_index("ix_connect_request_requester_contact_id", "connect_request", ["requester_contact_id"])
    op.create_index("ix_connect_request_target_item_id", "connect_request", ["target_item_id"])
    op.create_index("ix_connect_request_handler_staff_id", "connect_request", ["handler_staff_id"])
    op.create_index("ix_connect_request_opportunity_id", "connect_request", ["opportunity_id"])
    op.create_index("ix_connect_request_status", "connect_request", ["status"])
    op.create_index(
        "uq_connect_request_contact_item_open",
        "connect_request",
        ["requester_contact_id", "target_item_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'matching') AND deleted_at IS NULL"),
    )
    op.create_index(
        "ix_connect_request_daily_quota",
        "connect_request",
        ["requester_contact_id", "created_at"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_connect_request_target_status",
        "connect_request",
        ["target_item_id", "status"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "opportunity",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("origin", sa.String(32), nullable=False),
        sa.Column("source_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("connect_request_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("requester_company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_staff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stage", sa.String(32), nullable=False, server_default=sa.text("'new'")),
        sa.Column("amount_cents", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_opportunity_org_id", "opportunity", ["org_id"])
    op.create_index("ix_opportunity_origin", "opportunity", ["origin"])
    op.create_index("ix_opportunity_requester_company_id", "opportunity", ["requester_company_id"])
    op.create_index("ix_opportunity_owner_company_id", "opportunity", ["owner_company_id"])

    op.create_table(
        "domain_event_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_name", sa.String(64), nullable=False),
        sa.Column("aggregate_type", sa.String(64), nullable=False),
        sa.Column("aggregate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_domain_event_log_org_id", "domain_event_log", ["org_id"])
    op.create_index("ix_domain_event_log_event_name", "domain_event_log", ["event_name"])

    op.create_table(
        "staff_notification",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("staff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_staff_notification_org_id", "staff_notification", ["org_id"])
    op.create_index("ix_staff_notification_staff_id", "staff_notification", ["staff_id"])


def downgrade() -> None:
    op.drop_table("staff_notification")
    op.drop_table("domain_event_log")
    op.drop_table("opportunity")
    op.drop_index("ix_connect_request_target_status", table_name="connect_request")
    op.drop_index("ix_connect_request_daily_quota", table_name="connect_request")
    op.drop_index("uq_connect_request_contact_item_open", table_name="connect_request")
    op.drop_table("connect_request")
    op.drop_table("connect_target_item")
    op.drop_table("access_token")
    op.drop_table("staff_user")
    op.drop_table("member_contact")
    op.drop_table("member_company")

    bind = op.get_bind()
    for enum_name in ("connect_request_status", "staff_role", "principal_kind"):
        op.execute(sa.text(f"DROP TYPE IF EXISTS {enum_name}"))

