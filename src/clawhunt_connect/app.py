"""FastAPI 应用装配：异常映射统一成 {error:{code,message,details}}。"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .api import member_router, staff_router
from .errors import DomainError


def create_app() -> FastAPI:
    app = FastAPI(
        title="会员空间平台 · 对接请求接口",
        version="1.0.0",
        description="订单 2006：对接请求领域对象与员工受理接口",
    )

    @app.exception_handler(DomainError)
    async def handle_domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=exc.http_status, content=exc.to_payload())

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(member_router)
    app.include_router(staff_router)
    return app


app = create_app()

