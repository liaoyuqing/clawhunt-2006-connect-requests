"""逐条 AC 的机读验证：在 PostgreSQL 16 上跑真实 HTTP 接口，输出 docs/checks/ac-states.log。

每行格式：AC编号|期望值|实测值|证据文件
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from clawhunt_connect.app import create_app  # noqa: E402
from clawhunt_connect.db import get_session  # noqa: E402
from clawhunt_connect.demo_seed import seed_fictional_data  # noqa: E402

CHECKS_DIR = PROJECT_ROOT / "docs" / "checks"
LOG_PATH = CHECKS_DIR / "ac-states.log"
DETAIL_PATH = CHECKS_DIR / "ac-details.log"


def _base_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        raise SystemExit("未设置 TEST_DATABASE_URL")
    return url


def _schema_url(base: str, schema: str) -> str:
    parsed = make_url(base)
    query = dict(parsed.query)
    query["options"] = f"-csearch_path={schema}"
    return parsed.set(query=query).render_as_string(hide_password=False)


def _make_client(engine):
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    def _override():
        sess = factory()
        try:
            yield sess
        finally:
            sess.close()

    app = create_app()
    app.dependency_overrides[get_session] = _override
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def main() -> int:
    CHECKS_DIR.mkdir(parents=True, exist_ok=True)
    schema = f"t2006ac_{uuid.uuid4().hex[:10]}"
    admin = create_engine(_base_url(), future=True)
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))

    url = _schema_url(_base_url(), schema)
    config = Config(os.path.join(PROJECT_ROOT, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(PROJECT_ROOT, "alembic"))
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    try:
        command.upgrade(config, "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous

    engine = create_engine(url, future=True)
    session = sessionmaker(bind=engine, expire_on_commit=False, future=True)()
    seed = seed_fictional_data(session)
    session.commit()

    rows: list[str] = []
    details: list[str] = []

    def record(ac_id: str, expected: str, actual: str, evidence: str, detail: str = "") -> None:
        rows.append(f"{ac_id}|{expected}|{actual}|{evidence}")
        details.append(f"[{ac_id}] {detail}")

    client = _make_client(engine)
    buyer = _auth(seed.tokens["buyer"])
    manager = _auth(seed.tokens["manager"])

    # AC1：对自己企业的条目发起请求被拒绝
    response = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.own_item.id), "message": "想了解自家条目"},
        headers=buyer,
    )
    body = response.json()
    code = body.get("error", {}).get("code")
    record(
        "AC1",
        "HTTP 403 + error.code=connect_request.self_company_forbidden",
        f"HTTP {response.status_code} + error.code={code}",
        "docs/checks/ac-states.log",
        f"POST /api/mp/connect-requests target_item_id=自家条目 -> {response.status_code} {body}",
    )

    # AC2a：目标暂不接受对接时被拒绝
    response = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.paused_item.id), "message": "想对接"},
        headers=buyer,
    )
    body = response.json()
    code = body.get("error", {}).get("code")
    record(
        "AC2",
        "目标暂停对接: HTTP 409 + error.code=connect_request.target_not_accepting；"
        "重复未结束请求: HTTP 412 + error.code=connect_request.duplicate_open_request",
        f"目标暂停对接: HTTP {response.status_code} + error.code={code}",
        "docs/checks/ac-states.log",
        f"POST /api/mp/connect-requests target_item_id=暂停对接条目 -> {response.status_code} {body}",
    )

    # AC2b：重复的未结束请求被拒绝
    first = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "第一条对接申请"},
        headers=buyer,
    )
    second = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "第二条对接申请"},
        headers=buyer,
    )
    body = second.json()
    code = body.get("error", {}).get("code")
    record(
        "AC2-DUP",
        "HTTP 412 + error.code=connect_request.duplicate_open_request",
        f"首条 HTTP {first.status_code}；重复 HTTP {second.status_code} + error.code={code}",
        "docs/checks/ac-states.log",
        f"首条 -> {first.status_code}；重复 -> {second.status_code} {body}",
    )

    # AC3：留言含手机号或邮箱格式的虚构字符串时返回 422
    phone = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "请打 13800138000"},
        headers=buyer,
    )
    phone_body = phone.json()
    email = client.post(
        "/api/mp/connect-requests",
        json={
            "target_item_id": str(seed.open_item.id),
            "message": "邮箱 buyer.demo+tag@mail.example.com",
        },
        headers=buyer,
    )
    email_body = email.json()
    record(
        "AC3",
        "手机号与邮箱两种留言均 HTTP 422 + error.code=connect_request.contact_info_detected",
        (
            f"手机号: HTTP {phone.status_code} + error.code={phone_body.get('error', {}).get('code')} "
            f"+ detected={phone_body.get('error', {}).get('details', {}).get('detected')}；"
            f"邮箱: HTTP {email.status_code} + error.code={email_body.get('error', {}).get('code')} "
            f"+ detected={email_body.get('error', {}).get('details', {}).get('detected')}"
        ),
        "docs/checks/ac-states.log",
        f"手机号 -> {phone.status_code} {phone_body}；邮箱 -> {email.status_code} {email_body}",
    )

    # AC4：accept 后生成 origin=member_initiated 的商机且请求变为 converted
    request_id = first.json()["id"]
    accepted = client.post(f"/api/sd/connect-requests/{request_id}/accept", headers=manager)
    body = accepted.json()
    status = body.get("request", {}).get("status")
    origin = body.get("opportunity", {}).get("origin")
    opp_request = body.get("opportunity", {}).get("connect_request_id")
    record(
        "AC4",
        "HTTP 200 + request.status=converted + opportunity.origin=member_initiated",
        f"HTTP {accepted.status_code} + request.status={status} + opportunity.origin={origin}",
        "docs/checks/ac-states.log",
        (
            f"POST /api/sd/connect-requests/{request_id}/accept -> {accepted.status_code} "
            f"status={status} origin={origin} opportunity.connect_request_id={opp_request}"
        ),
    )

    # 附加：不向任何一方透露联系方式（响应体不含电话/邮箱字段）
    listing = client.get("/api/sd/connect-requests", headers=manager)
    payload = listing.text
    forbidden = [token for token in ("phone", "email", "contact", "wechat") if f'"{token}"' in payload]
    record(
        "AC-EXTRA",
        "员工列表响应体不含 phone/email/contact/wechat 字段",
        f"命中字段={forbidden if forbidden else '无'}",
        "docs/checks/ac-states.log",
        f"GET /api/sd/connect-requests -> {listing.status_code}，字段扫描结果 {forbidden if forbidden else '无'}",
    )

    client.close()
    session.close()
    engine.dispose()
    with admin.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    admin.dispose()

    LOG_PATH.write_text("\n".join(rows) + "\n", encoding="utf-8")
    DETAIL_PATH.write_text("\n".join(details) + "\n", encoding="utf-8")
    print("\n".join(rows))
    print(f"\n写出 {LOG_PATH.relative_to(PROJECT_ROOT)} 与 {DETAIL_PATH.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
