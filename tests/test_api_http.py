"""HTTP 层：状态码与 error.code 一一对应，响应体不泄露联系方式。"""

from __future__ import annotations


def _auth(seed, key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {seed.tokens[key]}"}


def test_api_create_returns_201(seed, client) -> None:
    response = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "想了解贵司的仓储资源"},
        headers=_auth(seed, "buyer"),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert body["requester_company_name"] == "会员企业甲（虚构）"
    raw = response.text
    assert "13800138000" not in raw
    assert "@" not in raw.split("requester_company_name")[0]


def test_api_self_company_403(seed, client) -> None:
    response = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.own_item.id), "message": "自荐"},
        headers=_auth(seed, "buyer"),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "connect_request.self_company_forbidden"


def test_api_target_not_accepting_409(seed, client) -> None:
    response = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.paused_item.id), "message": "想对接"},
        headers=_auth(seed, "buyer"),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "connect_request.target_not_accepting"


def test_api_duplicate_412(seed, client) -> None:
    payload = {"target_item_id": str(seed.open_item.id), "message": "第一次"}
    first = client.post("/api/mp/connect-requests", json=payload, headers=_auth(seed, "buyer"))
    assert first.status_code == 201
    second = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "第二次"},
        headers=_auth(seed, "buyer"),
    )
    assert second.status_code == 412
    assert second.json()["error"]["code"] == "connect_request.duplicate_open_request"


def test_api_contact_info_422(seed, client) -> None:
    response = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "请打 13800138000"},
        headers=_auth(seed, "buyer"),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "connect_request.contact_info_detected"
    assert response.json()["error"]["details"]["detected"] == ["phone"]


def test_api_email_422(seed, client) -> None:
    response = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "发 buyer.demo+tag@mail.example.com"},
        headers=_auth(seed, "buyer"),
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"]["detected"] == ["email"]


def test_api_accept_then_converted(seed, client) -> None:
    created = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "想对接"},
        headers=_auth(seed, "buyer"),
    )
    assert created.status_code == 201
    request_id = created.json()["id"]

    response = client.post(
        f"/api/sd/connect-requests/{request_id}/accept",
        headers=_auth(seed, "manager"),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["request"]["status"] == "converted"
    assert body["opportunity"]["origin"] == "member_initiated"
    assert body["opportunity"]["connect_request_id"] == request_id


def test_api_list_and_decline(seed, client) -> None:
    created = client.post(
        "/api/mp/connect-requests",
        json={"target_item_id": str(seed.open_item.id), "message": "想对接"},
        headers=_auth(seed, "buyer"),
    )
    request_id = created.json()["id"]

    listing = client.get("/api/sd/connect-requests", headers=_auth(seed, "manager"))
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == request_id

    declined = client.post(
        f"/api/sd/connect-requests/{request_id}/decline",
        json={"reason": ""},
        headers=_auth(seed, "manager"),
    )
    assert declined.status_code == 422
    assert declined.json()["error"]["code"] == "connect_request.decline_reason_required"

    ok = client.post(
        f"/api/sd/connect-requests/{request_id}/decline",
        json={"reason": "当前档期不匹配"},
        headers=_auth(seed, "manager"),
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "declined"


def test_api_missing_token_401(seed, client) -> None:
    response = client.get("/api/sd/connect-requests")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "connect_request.staff_auth_failed"


def test_api_member_token_cannot_use_staff_api(seed, client) -> None:
    response = client.get("/api/sd/connect-requests", headers=_auth(seed, "buyer"))
    assert response.status_code == 401

