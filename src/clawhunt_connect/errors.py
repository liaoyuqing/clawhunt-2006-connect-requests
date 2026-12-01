"""领域错误：每类拒绝都有独立的 error code 与 HTTP 状态。"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    code = "connect_request.error"
    http_status = 400
    default_message = "请求未被接受"

    def __init__(self, message: str | None = None, details: dict[str, Any] | None = None) -> None:
        self.message = message or self.default_message
        self.details = details or {}
        super().__init__(self.message)

    def to_payload(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }


class MemberNotVerified(DomainError):
    code = "connect_request.member_not_verified"
    http_status = 403
    default_message = "发起对接的会员尚未完成认证"


class MemberAuthFailed(DomainError):
    code = "connect_request.member_auth_failed"
    http_status = 401
    default_message = "会员凭证无效"


class StaffAuthFailed(DomainError):
    code = "connect_request.staff_auth_failed"
    http_status = 401
    default_message = "员工凭证无效"


class TargetItemNotFound(DomainError):
    code = "connect_request.target_item_not_found"
    http_status = 404
    default_message = "目标条目不存在或已下架"


class SelfCompanyForbidden(DomainError):
    code = "connect_request.self_company_forbidden"
    http_status = 403
    default_message = "不能对自己企业的条目发起对接请求"


class TargetNotAccepting(DomainError):
    code = "connect_request.target_not_accepting"
    http_status = 409
    default_message = "目标暂不接受对接"


class DuplicateOpenRequest(DomainError):
    code = "connect_request.duplicate_open_request"
    http_status = 412
    default_message = "该条目已有一条未结束的对接请求"


class DailyLimitExceeded(DomainError):
    code = "connect_request.daily_limit_exceeded"
    http_status = 429
    default_message = "当日对接请求已达上限"


class MessageTooLong(DomainError):
    code = "connect_request.message_too_long"
    http_status = 422
    default_message = "留言超过字数上限"


class ContactInfoDetected(DomainError):
    code = "connect_request.contact_info_detected"
    http_status = 422
    default_message = "留言中不得出现手机号、邮箱或微信号"


class RequestNotFound(DomainError):
    code = "connect_request.not_found"
    http_status = 404
    default_message = "对接请求不存在"


class RequestNotOpen(DomainError):
    code = "connect_request.not_open"
    http_status = 409
    default_message = "对接请求已结束，不能再受理"


class DeclineReasonRequired(DomainError):
    code = "connect_request.decline_reason_required"
    http_status = 422
    default_message = "拒绝必须填写原因"

