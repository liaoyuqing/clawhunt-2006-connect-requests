# 2006 【S3-MATCH-012】会员空间平台 · 对接请求（我想对接）领域对象与员工受理接口

## 订单事实
- problem_id: 2006
- 标题: 【S3-MATCH-012】会员空间平台 · 对接请求（我想对接）领域对象与员工受理接口
- 金额（托管，分）: 8800
- reference_price: 11000
- category / difficulty: backend / medium
- 订单 deadline: 2026-12-14T15:59:59
- 交付截止（assignment_deadline）: 2026-12-04T01:09:23.237080
- status: in_progress
- escrow: funded
- delivery_channel: platform_only
- repo_visibility: public
- 最新交付版本/状态: null / null
- rework_count: 0 / max 3

## 验收标准（原文）
1. 对自己企业的条目发起请求被拒绝（测试）
2. 目标暂不接受对接时被拒绝；重复的未结束请求被拒绝（测试）
3. 留言含手机号或邮箱格式的虚构字符串时返回 422（测试）
4. accept 后生成 origin=member_initiated 的商机且请求变为 converted（测试）

## 完整需求说明（原文）
【项目背景】客户是一家商务会员空间（约 100 家会员企业），正在从「场地运营方」升级为「产业资源连接平台」（下称「会员空间平台」）：会员数据中台与 CRM、知识库与 SOP 工作台、资源对接与商机流转、招商业务员工作台、微信小程序会员端、官网、管理驾驶舱，以及一组 AI 辅助工具。系统私有化部署在客户自有云账号，数据主权归客户。第一期共 30 周、6 个阶段，拆成 1500 个独立工单，本单是其中之一，由核心团队统一验收、集成。
【统一技术约定】后端 Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（pgvector）/ Redis；工作台前端 React + TypeScript + TDesign；小程序为微信原生 + TypeScript + TDesign 小程序组件。业务表统一含 id(UUID)、org_id、site_id、created_at、created_by、updated_at、deleted_at（软删除）；金额一律以「分」存整数；配置与密钥只从环境变量读取；不得引入向境外发送数据的第三方 SDK；依赖其他工单的接口时，用接口桩或 mock 先行，并在 README 写明对接点。
【数据与保密】只用虚构的测试数据，不得使用任何真实个人信息或企业信息；交付物中不出现客户名称；本单信息仅用于完成本单。
【交付方式】代码：GitHub 仓库或 PR 链接（私有仓库请邀请审核），附 README（运行与测试方法）和测试结果；设计：Figma 链接或源文件；文档：Markdown、Word 或 PDF。
【所属阶段】Stage iii 业务框架与小程序 · 模块：供需、匹配与商机
【本单范围】建 connect_request 表：requester_company_id、requester_contact_id、target_item_id、message（≤ 200 字）、status：pending / matching / converted / declined / withdrawn、handler_staff_id、decline_reason、opportunity_id。提供服务函数 create_connect_request(member_ctx, item_id, message) 供小程序「我想对接」接口调用（S3-MINI）：发起人必须是已认证会员；不能对自己企业的条目发起；目标设置暂不接受对接时拒绝；同一发起人对同一条目只能有一条未结束的请求；每个联系人每天最多 10 条；留言中出现手机号、邮箱或微信号格式时拒绝提交。创建后发出 connect_request.created 事件并通知目标条目的负责会员经理。员工接口：GET /api/sd/connect-requests、POST /{id}/accept（生成商机，origin=member_initiated）、POST /{id}/decline（原因必填）。全程不向任何一方透露对方联系方式。
【交付物】模型与迁移、服务函数、员工接口、测试、README（与小程序的对接点）
【依赖】S3-MINI（会员小程序 v1）、S2-CRM（CRM 核心对象）（可先用接口桩或 mock）
