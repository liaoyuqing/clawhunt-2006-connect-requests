"""测试夹具：一律跑在 PostgreSQL 16 + pgvector 上，不降级到 SQLite。

- 每次会话建一个独立 schema，迁移跑完再删，避免污染共享库。
- 连接串只从环境变量 TEST_DATABASE_URL 读取；脚本里不写口令。
"""

from __future__ import annotations

import os
import uuid
from typing import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from clawhunt_connect.demo_seed import DemoData, seed_fictional_data

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLES = [
    "staff_notification",
    "domain_event_log",
    "opportunity",
    "connect_request",
    "connect_target_item",
    "access_token",
    "staff_user",
    "member_contact",
    "member_company",
]


def _base_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.exit(
            "未设置 TEST_DATABASE_URL；本套用例要求 PostgreSQL 16 实例（本单不提供 SQLite 回退）",
            returncode=2,
        )
    return url


def _schema_url(base: str, schema: str) -> str:
    parsed = make_url(base)
    query = dict(parsed.query)
    query["options"] = f"-csearch_path={schema}"
    return parsed.set(query=query).render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def schema_name() -> str:
    return f"t2006_{uuid.uuid4().hex[:10]}"


@pytest.fixture(scope="session")
def engine(schema_name: str) -> Iterator[Engine]:
    admin_engine = create_engine(_base_url(), future=True)
    with admin_engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema_name}"))
        version = conn.execute(text("SHOW server_version")).scalar_one()
        assert version.startswith("16."), f"要求 PostgreSQL 16，实测 {version}"
        ext = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one_or_none()
        assert ext, "要求实例已安装 pgvector"

    url = _schema_url(_base_url(), schema_name)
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

    eng = create_engine(url, future=True)
    yield eng
    eng.dispose()
    with admin_engine.begin() as conn:
        conn.execute(text(f"DROP SCHEMA {schema_name} CASCADE"))
    admin_engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _configure_app_env(engine: Engine) -> Iterator[None]:
    from clawhunt_connect.settings import reset_settings_cache

    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = engine.url.render_as_string(hide_password=False)
    reset_settings_cache()
    yield
    if previous is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = previous
    reset_settings_cache()


@pytest.fixture()
def session(engine: Engine) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    sess = factory()
    sess.execute(text("TRUNCATE " + ", ".join(TABLES) + " CASCADE"))
    sess.commit()
    try:
        yield sess
    finally:
        sess.rollback()
        sess.close()


@pytest.fixture()
def seed(session: Session) -> DemoData:
    data = seed_fictional_data(session)
    # HTTP 用例走独立会话，必须提交后才能看到令牌与条目。
    session.commit()
    return data


@pytest.fixture()
def member_ctx(seed: DemoData):
    from clawhunt_connect.context import resolve_member

    return resolve_member(seed.session, seed.tokens["buyer"])


@pytest.fixture()
def staff_ctx(seed: DemoData):
    from clawhunt_connect.context import resolve_staff

    return resolve_staff(seed.session, seed.tokens["manager"])


@pytest.fixture()
def client(engine: Engine):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker as sm

    from clawhunt_connect.app import create_app
    from clawhunt_connect.db import get_session

    factory = sm(bind=engine, expire_on_commit=False, future=True)

    def _override() -> Iterator[Session]:
        sess = factory()
        try:
            yield sess
        finally:
            sess.close()

    app = create_app()
    app.dependency_overrides[get_session] = _override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
