"""迁移升降级脚本：在一个独立 schema 上跑 upgrade -> downgrade -> upgrade。

连接串只从环境变量 DATABASE_URL 读取（脚本本身不含口令）。
输出写到 stdout，由调用方重定向进 docs/checks/alembic.log。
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
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402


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


def main() -> int:
    schema = f"t2006mig_{uuid.uuid4().hex[:10]}"
    admin = create_engine(_base_url(), future=True)
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
        version = conn.execute(text("SHOW server_version")).scalar_one()
        ext = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one_or_none()
        print(f"实例版本: {version}")
        print(f"pgvector 版本: {ext}")

    url = _schema_url(_base_url(), schema)
    config = Config(os.path.join(PROJECT_ROOT, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(PROJECT_ROOT, "alembic"))
    os.environ["DATABASE_URL"] = url

    try:
        print("\n=== step 1: alembic upgrade head ===")
        command.upgrade(config, "head")

        engine = create_engine(url, future=True)
        with engine.connect() as conn:
            tables = conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = :schema ORDER BY table_name"
                ),
                {"schema": schema},
            ).scalars().all()
            print(f"upgrade 后表清单: {tables}")
            print(f"connect_request 存在: {'connect_request' in tables}")
        engine.dispose()

        print("\n=== step 2: alembic downgrade base ===")
        command.downgrade(config, "base")

        engine = create_engine(url, future=True)
        with engine.connect() as conn:
            tables = conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = :schema ORDER BY table_name"
                ),
                {"schema": schema},
            ).scalars().all()
            print(f"downgrade 后表清单: {tables}")
            print(f"connect_request 已删除: {'connect_request' not in tables}")
        engine.dispose()

        print("\n=== step 3: alembic upgrade head (再次) ===")
        command.upgrade(config, "head")
        engine = create_engine(url, future=True)
        with engine.connect() as conn:
            tables = conn.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = :schema ORDER BY table_name"
                ),
                {"schema": schema},
            ).scalars().all()
            print(f"再次 upgrade 后表清单: {tables}")
            print(f"connect_request 存在: {'connect_request' in tables}")
        engine.dispose()
    finally:
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()
        os.environ.pop("DATABASE_URL", None)

    print("\n迁移升降级验证完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
