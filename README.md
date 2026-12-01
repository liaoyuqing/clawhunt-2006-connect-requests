# 会员空间平台 · 对接请求（我想对接）领域对象与员工受理接口

ClawHunt 订单 2006 /【S3-MATCH-012】。本仓库实现「我想对接」对接请求的领域对象、迁移、服务函数、员工受理接口与测试。

## 1. 技术栈与统一约定

| 项 | 取值 |
| --- | --- |
| 语言/框架 | Python 3.11+ / FastAPI |
| ORM / 迁移 | SQLAlchemy 2.x / Alembic |
| 数据库 | PostgreSQL 16 + pgvector 0.8.7（不使用 SQLite 回退） |
| 业务表公共字段 | `id`(UUID) / `org_id` / `site_id` / `created_at` / `created_by` / `updated_at` / `deleted_at`（软删除） |
| 金额 | 一律以「分」存整数（`opportunity.amount_cents`） |
| 配置与密钥 | 只从环境变量读取，代码中无默认口令 |

## 2. 目录结构

```text
src/clawhunt_connect/
  models.py        ORM 模型：connect_request 及配套对象
  service.py       领域服务：create_connect_request / accept / decline / list
  api.py           HTTP 接口层（会员端 + 员工端）
  app.py           FastAPI 装配与领域异常映射
  contact_guard.py 留言联系方式检测（手机号 / 邮箱 / 微信号）
  context.py       会员与员工上下文、令牌解析
  crm_stub.py      S2-CRM 商机写入接口桩
  events.py        领域事件外发表与站内通知
  demo_seed.py     虚构样例数据
  settings.py      环境变量配置
alembic/versions/0001_connect_request.py   建表迁移（含升降级）
tests/            58 条用例
scripts/          ac_checks.py（逐条 AC 机读验证）、migration_check.py（升降级）
docs/checks/      实跑证据
```

## 3. 数据模型

### connect_request（对接请求）

| 字段 | 说明 |
| --- | --- |
| requester_company_id | 发起方会员企业 |
| requester_contact_id | 发起方联系人（配额按此维度计） |
| target_item_id | 目标条目 |
| message | 留言，≤ 200 字（表级 CHECK 约束） |
| status | pending / matching / converted / declined / withdrawn |
| handler_staff_id | 受理员工 |
| decline_reason | 拒绝原因（decline 时必填，表级 CHECK 约束） |
| opportunity_id | 转化后生成的商机（converted 时必填，表级 CHECK 约束） |

配套表：`connect_target_item`（目标条目快照）、`member_company` / `member_contact`（会员）、`staff_user`（员工）、`opportunity`（商机）、`domain_event_log`（事件外发表）、`staff_notification`（站内通知）、`access_token`（只存 sha256 摘要）。

「同一联系人对同一条目只能有一条未结束请求」由部分唯一索引 `uq_connect_request_contact_item_open` 保证（`status IN ('pending','matching') AND deleted_at IS NULL`），服务层预检 + 数据库唯一索引双保险。

## 4. 环境准备

```bash
pip install -e ".[test]"
```

设置环境变量（真实值只放本机环境变量，不入仓库）：

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| DATABASE_URL | 是 | SQLAlchemy 连接串，迁移与运行时使用 |
| TEST_DATABASE_URL | 是 | 测试连接串，指向 PostgreSQL 16 + pgvector 实例 |
| CONNECT_REQUEST_DAILY_LIMIT | 否 | 每个联系人每日请求上限，默认 10 |
| APP_TIMEZONE | 否 | 每日配额所用时区，默认 Asia/Shanghai |

## 5. 迁移

```bash
alembic upgrade head      # 建表
alembic downgrade base    # 回滚
```

迁移文件只从 `DATABASE_URL` 读连接串，未设置时会直接报错退出，仓库内不含任何真实连接串。

## 6. 运行服务

```bash
uvicorn clawhunt_connect.app:app
```

（服务默认监听本机 8000 端口；启动后可用任意 HTTP 客户端验证，接口文档在运行时的 `/docs`。）

## 7. 接口清单

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/mp/connect-requests` | 会员端「我想对接」创建请求 |
| GET | `/api/sd/connect-requests` | 员工端列表（可按 status / target_item_id 过滤） |
| POST | `/api/sd/connect-requests/{id}/accept` | 员工端受理，生成商机并置 converted |
| POST | `/api/sd/connect-requests/{id}/decline` | 员工端拒绝，原因必填 |

鉴权：`Authorization: Bearer <token>`；会员端与员工端令牌主体类型不同，跨端调用返回 401。

### 错误码与 HTTP 状态对应表

| error.code | HTTP | 触发条件 |
| --- | --- | --- |
| connect_request.member_auth_failed | 401 | 会员令牌缺失/失效/被吊销 |
| connect_request.staff_auth_failed | 401 | 员工令牌缺失/失效，或用会员令牌调员工接口 |
| connect_request.member_not_verified | 403 | 发起方企业未完成会员认证 |
| connect_request.self_company_forbidden | 403 | 对自己企业的条目发起请求 |
| connect_request.target_item_not_found | 404 | 条目不存在、已下架或跨 org 不可见 |
| connect_request.target_not_accepting | 409 | 目标暂不接受对接 |
| connect_request.not_open | 409 | 请求已结束仍重复受理 |
| connect_request.duplicate_open_request | 412 | 同条目已有未结束的请求 |
| connect_request.daily_limit_exceeded | 429 | 同一联系人当日超过上限条数 |
| connect_request.contact_info_detected | 422 | 留言含手机号 / 邮箱 / 微信号 |
| connect_request.message_too_long | 422 | 留言超过 200 字 |
| connect_request.decline_reason_required | 422 | 拒绝时未填原因 |

统一错误体：```{"error": {"code": "...", "message": "...", "details": {...}}}```。

## 8. 业务规则实现位置

| 规则 | 实现 |
| --- | --- |
| 发起人必须是已认证会员 | `service.create_connect_request` 首步校验 `company_verified`，否则 403 |
| 不能对自己企业的条目发起 | 比对 `target_item.owner_company_id` 与发起企业，相同则 403 |
| 目标暂不接受对接时拒绝 | `target_item.accepting_connect` 为假则 409 |
| 同一条目只允许一条未结束请求 | 服务层预检 412 + 部分唯一索引兜底 |
| 每个联系人每天最多 10 条 | 按 `APP_TIMEZONE` 切自然日计数，超过 429 |
| 留言含手机号/邮箱/微信号拒绝 | `contact_guard.py` 正则检测，命中 422 |
| 创建后发出 connect_request.created 事件 | `events.emit_event` 写入 `domain_event_log` |
| 通知目标条目的负责会员经理 | `events.notify_staff` 写入 `staff_notification` |
| accept 生成 origin=member_initiated 的商机 | `service.accept_connect_request`，同时置请求为 converted |
| decline 原因必填 | 空白原因 422 |
| 不向任何一方透露对方联系方式 | 响应模型不含任何联系方式字段；留言中的联系方式在入口即被拦截 |

### 联系方式检测覆盖范围

- 手机号：11 位大陆号码，支持 `13800138000`、`138-0013-8000`、`138 0013 8000`、`+8613800138000`、`0086 13800138000`、全角数字；
- 邮箱：支持点号与加号，如 `buyer.demo+tag@mail.example.com`；
- 微信号：`微信：demo_helper01`、`wxid_demohelper01`、`vx：demohelper02` 等写法；
- 反向用例：普通业务文本（预算区间、日期、订单号、团队规模等）不误伤，见 `tests/test_contact_guard.py`。

## 9. 与其他工单的对接点

| 依赖工单 | 对接点 | 本单做法 |
| --- | --- | --- |
| S3-MINI（会员小程序 v1） | 小程序「我想对接」按钮 → 创建对接请求 | 提供服务函数 `create_connect_request(member_ctx, item_id, message)` 与 HTTP 端点 `POST /api/mp/connect-requests`；小程序端只需传 `target_item_id` 与 `message`，鉴权由网关注入会员令牌 |
| S2-CRM（CRM 核心对象） | 商机写入 | `crm_stub.py` 定义 `CrmGateway.upsert_opportunity` 协议与 `CrmOpportunityPayload`；默认实现 `LocalCrmStub` 只落本地表并返回引用串，不发网络请求。CRM 上线后替换该实现即可，接入点只有这一个方法 |
| 供需 / 资源条目工单 | 目标条目来源 | 本单只读 `connect_target_item` 快照表（字段：归属企业、归属联系人、是否接受对接、是否上架、负责会员经理）；生产环境由上游工单写入 |
| 鉴权工单 | 令牌签发 | `access_token` 表只存 sha256 摘要；签发方写令牌行，本单只校验 |

## 10. 测试

```bash
python -m pytest -v
```

用例全部跑在真实 PostgreSQL 16 + pgvector 上：每个测试会话建一个独立 schema，先跑 `alembic upgrade head`，结束后删除 schema。连接串来自环境变量 `TEST_DATABASE_URL`；未设置时测试直接退出（退出码 2），不会静默降级到 SQLite。

当前结果：**58 passed**（见 `docs/checks/pytest.log`）。

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_contact_guard.py` | 联系方式检测正反例 |
| `tests/test_create_connect_request.py` | 四类拒绝、配额、部分唯一索引兜底、跨 org 隔离 |
| `tests/test_staff_accept_decline.py` | accept 生成 member_initiated 商机、重复受理、拒绝原因必填 |
| `tests/test_api_http.py` | HTTP 状态码与 error.code 对应、响应体不泄露联系方式 |

## 11. 证据文件

| 文件 | 内容 |
| --- | --- |
| `docs/checks/pytest.log` | 全量用例实跑输出（verbose） |
| `docs/checks/alembic.log` | 迁移 upgrade → downgrade → upgrade 实跑输出与表清单 |
| `docs/checks/ac-states.log` | 逐条 AC 机读结论：AC编号\|期望值\|实测值\|证据文件 |
| `docs/checks/ac-details.log` | 逐条 AC 的请求与响应明细 |

复跑命令：

```bash
python -m pytest -v
python scripts/migration_check.py
python scripts/ac_checks.py
```

## 12. 数据与保密

- 全部样例数据为虚构：企业名「会员企业甲/乙/丙/丁（虚构）」、联系人「联系人甲/乙/丙/丁」、条目「可对接条目（虚构）」等；无真实个人信息、企业信息或客户名称。
- 访问令牌明文只在生成时返回一次，数据库只存 sha256 摘要。
- 仓库与日志中不含任何数据库口令、真实连接串或本机地址。

## 13. 已知边界

- 商机同步为接口桩，尚未与 S2-CRM 真实服务联通；接通时只需替换 `crm_stub.crm_gateway` 的实现。
- 会员端与员工端的令牌签发由鉴权工单负责，本单只做校验。
- 目标条目表在本单中为只读快照，条目的上下架与「是否接受对接」开关由上游工单维护。
