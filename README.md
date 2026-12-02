# Pj4 Agent Calling — AI 外呼获客助手

基于 LangChain 的 Agent 骨架：支持**飞书 / 企业微信 / 钉钉**三个渠道（单进程单通道），机器人提供客户查询、外呼任务状态查询与启停；一知 AICC 负责外呼与通话回收；高意向通话经 AI 分析后自动派单给销售，同步到对应渠道的待办与通知。客户名单来自企查查导出。

## 架构

两条链路共用 MySQL 业务库：

```
【对话侧】渠道长连接 → app/router（thread_id = 会话标识）
  飞书 run_feishu.py / 企微 run_wecom.py / 钉钉 run_dingtalk.py
               → BaseAgent（create_agent，工具按渠道注入）
                    ├─ 短期记忆：PostgreSQL checkpoint（LangGraph AsyncPostgresSaver）
                    ├─ 上下文裁剪：最近 10 轮 + 6000 token 上限
                    └─ 工具：客户查询 / 仪表盘 / 任务状态·启动·暂停 / 渠道待办
                              （飞书另有成员查找 / 主动消息 / 任务）

【外呼侧】run_sync 轮询一知 → ingest 入库（call_record）
               ├─ 阻断闸门：空号 / 拒接 / 黑名单 / 勿扰 → 不派单
               ├─ 高意向标签 → dispatch_notice + lead_brief
               ├─ run_analyzer：LLM 结构化分析 → 裁决（撤销 / 保留 / 补派）
               └─ 通知：飞书/钉钉 → run_notifier 发任务卡；
                       企微 → run_wecom 内嵌 worker 发长连接私聊 + 建企微待办
```

两套库分工明确：**MySQL 存业务数据，PostgreSQL 只存对话 checkpoint**，两者无外键、无跨库 join。

> 渠道由 `.env` 的 `CHANNEL` 决定（feishu / wecom / dingtalk），回调、入库、分析、通知进程据此选派单列。聊天进程单进程单通道，`run_*.py` 各自硬编码渠道名；同时只能跑一个渠道的聊天进程。

## 功能清单

| 能力 | 实现状态 | 说明 |
|---|---|---|
| 客户档案按姓名/手机号查询 | ✅ 完成 | 三渠道通用，`query_customer_profile` 查本地 MySQL |
| 外呼任务状态/概况查询 | ✅ 完成 | `query_aicc_task_status`：语义匹配 → 筛选卡 → 列表卡 → 概况；Redis 缓存 60 秒 |
| 任务启动 / 暂停 | ✅ 完成 | 飞书 / 钉钉 / 企微均支持 |
| 飞书机器人接入 | ✅ 完成 | 长连接 + 流式卡片回复；含成员查找 / 主动消息 / 飞书任务 |
| 企业微信机器人接入 | ✅ 完成 | 智能机器人长连接；概况发 Markdown 文本（卡片 `sub_title_text` 限 8 行会截断），支持状态查询 / 启动 / 暂停 / 建待办；**暂不支持创建外呼任务** |
| 钉钉机器人接入 | ✅ 完成 | Stream 模式长连接 + AI 卡片；支持查询 / 创建 / 启动 / 暂停 / 建待办 |
| 一知 AICC 对接 | ✅ 完成 | Cookie 通道（AES 加密密码 + 失效重登）+ OpenAPI 通道（任务详情 / 启动 / 可启动列表，可按功能开关切换，凭证不全自动降级 Cookie）；话术 BOT 取自 `.env` 白名单 |
| 销售对话短期记忆 | ✅ 完成 | PG checkpoint 按发送人 ID 持久化，重启不丢；最近 10 轮 + token 上限裁剪 |
| 群聊支持 | ❌ 已关闭 | 只处理单聊，群消息直接忽略；`ALLOW_GROUP_CHAT=true` 可恢复（飞书） |
| 企查查名单导入 | ✅ 脚本可用 | `sql/012_import_qichacha.py`，按统一社会信用代码归并企业 |
| 通话与转写回收 | ✅ 完成（轮询） | `run_sync` 定时增量拉取，去重、失败日志、多进程互斥；回调通道代码就绪，公网入口受证书限制 |
| AI 意向分析 | ✅ 完成 | 9 字段结构化输出（等级 / 理由 / 原话 / 需求 / 异议 / 话术），可合并历史通话 |
| 高意向派单 | ✅ 完成 | 标签触发 → 阻断闸门 → 轮转销售 → 渠道待办 + 通知；AI 可撤销 / 补派并记录 `level_consistent` |
| 客户分析简报 | ✅ 完成 | Markdown 简报本地留档 + 上传渠道任务附件 |
| 好客搜客户导出 | ❌ 已下线 | 2026-11-16 删除相关代码，改由一知承接 |

## 快速开始

```powershell
# 1. 克隆 & 创建虚拟环境（必须用项目 .venv；全局 python 缺 aibot / psycopg 等依赖，起不来）
git clone git@github.com:Aitials/Pj4_Agent_Calling.git
cd Pj4_Agent_Calling
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 2. 复制模板并填写真实值（.env 已 gitignore）
copy .env.example .env

# 3. 初始化 MySQL 业务库（自动建库、跑 0*.sql 建表、插测试数据）
.venv\Scripts\python.exe sql\000_init_db.py
# 生产部署加 --no-seed（不插测试数据）；需要重建加 --recreate（旧表删除，数据不保留）

# 4. 执行后续 .py 迁移（见下方「数据库迁移」，按编号顺序 013 → 035）

# 5. 初始化 PostgreSQL 记忆库（只需建空库，checkpoint 表由程序启动时自动创建）
psql -U postgres -c "CREATE DATABASE agent_calling_memory;"

# 6. 终端单轮测试（无记忆，仅验证模型与工具链路）
.venv\Scripts\python.exe main.py "查一下客户 13800001111 的档案"

# 7. 启动渠道长连接（带完整短期记忆）—— 三选一，CHANNEL 需与之一致
.venv\Scripts\python.exe run_feishu.py     # CHANNEL=feishu
.venv\Scripts\python.exe run_wecom.py      # CHANNEL=wecom
.venv\Scripts\python.exe run_dingtalk.py   # CHANNEL=dingtalk
```

### 外呼链路常驻进程

下面进程按需启动；都支持 `--once` 只跑一轮，调试时优先用 `--once`。**`CHANNEL` 必须与聊天进程一致。**

```powershell
# 轮询一知通话记录 → 入库 → 派单（默认 60 秒一轮）
.venv\Scripts\python.exe scripts\run_sync.py --interval 60

# AI 分析 + 派单裁决（默认 10 秒扫描一次）
.venv\Scripts\python.exe scripts\run_analyzer.py --interval 10

# 飞书 / 钉钉 派单通知（默认 5 秒扫描一次）
# 注意：企微渠道被本进程排除，企微通知由 run_wecom 内嵌的通知 worker 代发
.venv\Scripts\python.exe scripts\run_notifier.py --interval 5

# 一知回调接收（可选；需公网 HTTPS 入口，未接通时靠轮询兜底）
.venv\Scripts\python.exe scripts\run_callback.py
```

单轮演练：

```powershell
.venv\Scripts\python.exe scripts\run_sync.py --once
.venv\Scripts\python.exe scripts\run_analyzer.py --once --batch 5
.venv\Scripts\python.exe scripts\run_notifier.py --once
# 只读拉取（不写库）：
.venv\Scripts\python.exe scripts\sync_call_records.py --job <任务ID> --days 7 --dry-run
```

## `.env` 配置

### 必填项

```ini
# ===== 模型服务（OpenAI 兼容）=====
LLM_API_KEY=                    # 必填，默认走 glm-4.5-air

# ===== 当前运行渠道（单进程单通道）=====
# feishu / wecom / dingtalk；回调 / 入库 / 分析 / 通知据此选派单列，必须与聊天进程一致
CHANNEL=feishu

# ===== MySQL（业务数据）=====
MYSQL_PASSWORD=                 # 必填
MYSQL_DATABASE=                 # 必填，如 agent_calling

# ===== PostgreSQL（对话 checkpoint）=====
PG_PASSWORD=                    # 必填
PG_DATABASE=agent_calling_memory
PG_SCHEMA=memory
```

### 渠道凭证（按需填写，启动对应渠道才需要）

```ini
# ===== 飞书 =====
FEISHU_APP_ID=
FEISHU_APP_SECRET=

# ===== 企业微信智能机器人（长连接）=====
# 管理后台 → 智能机器人 → API 模式 → 长连接，页面生成 Bot ID 与 Secret
WECHAT_BOT_ID=
WECHAT_BOT_SECRET=
# 自建应用凭证：用于换取 access_token（通讯录同步、wot ID 转明文工号），可留空
WECHAT_CORP_ID=
WECHAT_AGENT_ID=
WECHAT_AGENT_SECRET=

# ===== 钉钉企业内部应用（Stream 模式）=====
DINGTALK_CLIENT_ID=
DINGTALK_CLIENT_SECRET=
DINGTALK_CORP_ID=               # 本期无 H5 免登，可留空
DINGTALK_ROBOT_CODE=            # 主动发消息的 robotCode
DINGTALK_AGENT_ID=              # 预留
DINGTALK_CARD_TEMPLATE_FORM=    # 卡片表单模板 ID；留空用官方测试模板，生产须换自有模板
```

### 一知 AICC

```ini
# ===== Cookie 通道（外呼链路，登录态自动续期）=====
AICC_PHONE=
AICC_PASSWORD=
AICC_COOKIE=                    # 首次可留空，登录成功后自动回写
AICC_DIALOG_BOTS=               # 新建任务可选的话术 BOT 白名单，格式 123:名称,456:名称

# ===== OpenAPI 通道（任务详情 / 启动 / 可启动列表；三件套不全自动降级 Cookie）=====
AICC_APP_KEY=
AICC_APP_SECRET=
AICC_TENANT_SIGN=
AICC_OPENAPI_BASE_URL=https://openapi.tanyibot.com
AICC_OPENAPI_VERSION=v1
AICC_OPENAPI_MAX_CONCURRENCY=3  # 默认 3

# ===== 通道开关（阶段一）：取值 openapi / cookie，默认 openapi =====
# 回退方式：把对应项改成 cookie 后重启即可切回旧通道
AICC_CHANNEL_JOB_DETAIL=openapi
AICC_CHANNEL_JOB_START=openapi
AICC_CHANNEL_STARTABLE_JOBS=openapi
```

可选配置：`HISTORY_MAX_ROUNDS`（默认 10）、`HISTORY_MAX_TOKENS`（默认 6000）、`AGENT_RECURSION_LIMIT`（默认 12）、`PG_POOL_MAX`（默认 5）、`ALLOW_GROUP_CHAT`（默认 false）、`AICC_DASHBOARD_TTL`（默认 600）、`AICC_TASK_STATUS_TTL`（默认 60）。

Redis 与一知回调均可暂不配置：Redis 不可用时缓存自动降级（不影响拉取），回调相关变量只在启动 `run_callback.py` 时必填。完整清单见 `.env.example`。

## 数据库迁移

业务库初始化与演进分两步：

1. **初始化**：`sql/000_init_db.py` 自动建库，执行 `sql/` 下所有 `0*.sql` 建表脚本（001~010、020~024、027），再插入 3 家测试企业数据。生产部署加 `--no-seed` 跳过测试数据。所有建表均 `IF NOT EXISTS`，可重复执行。
2. **后续迁移**：`sql/` 下的 `.py` 迁移需**按编号顺序手动执行**，均做存在性检查、可重复执行：

```powershell
.venv\Scripts\python.exe sql\013_alter_call_record_aicc.py
.venv\Scripts\python.exe sql\025_rebuild_dispatch_notice_v3.py
.venv\Scripts\python.exe sql\026_alter_agent_analysis_v3.py
.venv\Scripts\python.exe sql\028_alter_dispatch_notice_attachment.py
.venv\Scripts\python.exe sql\030_migrate_notify.py
.venv\Scripts\python.exe sql\031_alter_dispatch_notice_sending_at.py
.venv\Scripts\python.exe sql\032_alter_dispatch_channel.py
.venv\Scripts\python.exe sql\033_create_dingtalk_user.py
.venv\Scripts\python.exe sql\034_alter_wecom_dispatch.py
.venv\Scripts\python.exe sql\035_create_wecom_user.py
```

| 迁移 | 作用 |
|---|---|
| 013 | `call_record` 增加 AICC 字段 |
| 025 | 重建 `dispatch_notice`（v3）—— **DROP+CREATE，重跑会清空该表历史数据** |
| 026 | `agent_analysis` 升级 v3 |
| 028 | `dispatch_notice` 增加附件字段 |
| 030 | 通知表数据迁移 |
| 031 | `dispatch_notice` 增加 `sending_at` |
| 032 | 派单按渠道独立（游标主键 `id`→`channel`、通知表增加 `channel` / `todo_id`） |
| 033 | 钉钉本地成员表 |
| 034 | 企微派单相关字段 |
| 035 | 企微本地成员表 `wecom_user` + `sales_assignee.wecom_open_id` + 通知出站队列 `wecom_notify_outbox` |

> 企微派单前置：执行完 035 后，需在 `sales_assignee` 表为参与轮转的销售填入 `wecom_open_id`（wot 形态 ID，首次对话会自动采集到 `wecom_user` 表）。各渠道派单寻址列：飞书 `open_id`、企微 `wecom_open_id`、钉钉 `dingtalk_userid`。

## 测试

项目 `.venv` 未安装 pytest，统一用 **unittest** 通过 `test/run_all.py` 运行：

```powershell
# 默认跑 fast 套件（纯本地：编译检查 + 离线自检 + 文件/配置校验 + 卡片单测）
.venv\Scripts\python.exe -m test.run_all

# 指定套件，逗号分隔
.venv\Scripts\python.exe -m test.run_all --suite fast,channels

# 列出所有套件与用例（不执行）
.venv\Scripts\python.exe -m test.run_all --list
```

| 套件 | 内容 | 开启条件 |
|---|---|---|
| `fast` | 编译检查、离线自检、文件 / 配置校验、企微卡片单测、企微身份解析 | 默认开启，纯本地 |
| `db` | 业务库 schema / 种子数据校验 | `RUN_DB_TESTS=1` |
| `integration` | 端到端流水线单轮演练 | `RUN_INTEGRATION_TESTS=1` |
| `channels` | 三渠道连通性测试 | `RUN_CHANNEL_TESTS=1` |
| `all` | 以上全部 | 需对应环境变量齐全 |

真机通知相关测试另需 `ALLOW_REAL_NOTIFY=1`，钉钉真实创建任务需 `RUN_DINGTALK_CREATE_FLOW=1`。

## 短期记忆实现

- **存储**：LangGraph `AsyncPostgresSaver`，checkpoint 表由 `saver.setup()` 自动创建（`checkpoints` / `checkpoint_blobs` / `checkpoint_writes` / `checkpoint_migrations`），落在 `PG_SCHEMA` 指定的 schema 下。
- **会话标识**：`thread_id` = 发送人 ID（飞书 `open_id` / 企微 wot ID / 钉钉 userid；群聊已关闭，见 `ALLOW_GROUP_CHAT`）。
- **读写时机**：每轮只把本轮 user 消息交给 Agent，历史由图状态自动加载；回复过程中 checkpoint 自动落盘，无需手工写库。
- **上下文裁剪**：`app/agents/base_agent.py` 的 `_TrimHistoryMiddleware` 先保留最近 `HISTORY_MAX_ROUNDS` 轮（以 `HumanMessage` 为边界，避免拆散 tool call），再用 `HISTORY_MAX_TOKENS` 兜底。**只裁剪送给模型的内容，checkpoint 仍保留完整对话**。
- **并发控制**：同一 `thread_id` 在 `app/router` 内串行处理，避免并发写 checkpoint 互相覆盖。
- **清理会话**：按线程删除，例如 `await saver.adelete_thread(thread_id)`。

## 目录结构

```
├── app/
│   ├── agents/                   # base_agent（对话主 Agent）+ customer_agent（分析子 Agent）
│   ├── callback/                 # 一知回调接收（FastAPI + 签名校验 + AES 解密 + 解析）
│   ├── cards/                    # 渠道卡片：feishu / wecom / dingtalk
│   ├── channels/                 # 渠道长连接通道：feishu / wecom / dingtalk
│   ├── clients/                  # 外部平台客户端：tanyibot / tanyibot_openapi / aicc_call_record / feishu_api / wecom_api / wecom_todo / dingtalk_todo
│   ├── core/                     # 配置、缓存、枚举、表单、文本对齐
│   ├── flows/                    # 多步交互流程（外呼任务状态/启动/暂停等）
│   ├── repositories/             # 数据访问：客户、通话、派单、分析、简报、同步游标、企微/钉钉成员
│   ├── router/                   # 消息路由（渠道 → Agent）
│   ├── schemas/                  # Pydantic 数据模型
│   ├── services/                 # 业务编排：同步、入库、意向判定、AI 分析、裁决、简报、企微通知
│   └── tools/                    # LangChain @tool 层（按渠道注入）
├── scripts/                      # 常驻进程与运维脚本（run_sync / run_analyzer / run_notifier / run_callback 及各渠道自检探针）
├── sql/                          # 建表与迁移脚本（000_init_db.py 初始化 + 001~035 迁移）
├── test/                         # 测试套件（run_all.py 统一入口）
├── state/                        # 运行时状态：日志 / 简报 / 转写（gitignore）
├── main.py                       # 终端单轮入口（无记忆）
├── run_feishu.py                 # 飞书长连接入口（带记忆）
├── run_wecom.py                  # 企业微信长连接入口（带记忆 + 内嵌通知 worker）
├── run_dingtalk.py               # 钉钉长连接入口（带记忆）
└── requirements.txt
```

## Agent 工具（按渠道）

| 工具 | 飞书 | 企微 | 钉钉 | 说明 |
|---|---|---|---|---|
| `query_customer_profile` | ✅ | ✅ | ✅ | 客户档案查询 |
| `query_aicc_dashboard` | ✅ | ✅ | ✅ | 一知看板数据 |
| `query_aicc_task_status` | ✅ | ✅ | ✅ | 任务状态 / 概况查询 |
| `open_create_task_form` | ✅ | ❌ | ✅ | 新建外呼任务（企微暂不支持） |
| `open_start_task_form` | ✅ | ✅ | ✅ | 启动任务 |
| `open_pause_task_form` | ✅ | ✅ | ✅ | 暂停任务 |
| `find_feishu_member` | ✅ | ❌ | ❌ | 飞书成员查找 |
| `send_feishu_message` | ✅ | ❌ | ❌ | 飞书主动消息 |
| `create_feishu_task` | ✅ | ❌ | ❌ | 飞书任务 |
| `create_wecom_todo` | ❌ | ✅ | ❌ | 企微待办 |
| `create_dingtalk_todo` | ❌ | ❌ | ✅ | 钉钉待办 |

## 技术栈

| 组件 | 版本 | 备注 |
|---|---|---|
| Python | 3.14.7 | venv |
| LangChain | 1.5.0 | create_agent + middleware |
| langgraph-checkpoint-postgres | 3.2.1 | 对话 checkpoint |
| psycopg | 3.3.x | PostgreSQL 驱动（异步连接池） |
| pymysql | 1.2.x | MySQL 驱动 |
| lark-oapi | 1.7.5 | 飞书长连接 |
| wecom-aibot-python-sdk | 1.0.2 | 企业微信智能机器人长连接 |
| dingtalk-stream | 0.24.3 | 钉钉 Stream 长连接 |
| redis | 8.x | 看板 / 任务状态缓存（不可用自动降级） |
| fastapi / uvicorn | 0.163 / 0.54 | 一知回调接收 |
| httpx | 0.28.x | 一知接口调用 |

> Windows 注意：psycopg 异步连接池不支持默认的 `ProactorEventLoop`，`run_feishu.py` / `run_wecom.py` 已显式改用 `asyncio.SelectorEventLoop`。

## 文档索引

仓库内跟踪的文档：

| 文档 | 内容 |
|---|---|
| `DEPLOY.md` | 部署说明 |
| `企业微信凭证申请说明.md` | 企微凭证申请步骤（发管理员） |
| `企业微信渠道开发计划.md` | 企微渠道开发计划与进度 |

> 设计与接口原始文档统一放在本地 `AI messages/`，该目录已 `.gitignore`，不随仓库分发。

## 安全约定

- `.env`、`state/`、`AI messages/`、`.idea/`（除 `.idea/vcs.xml` 外）均已 `.gitignore`
- 数据库密码、各渠道密钥只写 `.env`，不提交仓库

## 下一步（待做）

1. 真实名单导入验证：企查查 Excel 入库后，确认通话号码能反查到 `credit_code`（否则不派单）
2. 录音本地留档 / 对象存储转存（当前只保存供应商 URL，存在过期风险）
3. 打通回调公网入口（证书问题），让实时回调替代 / 补充轮询
4. 一知任务号落库到 `outbound_job`，补齐任务↔供应商映射与对账
5. 企微渠道补齐「创建外呼任务」能力（当前仅飞书 / 钉钉支持）
6. 统计看板（接通率 / 意向分布 / 时效）与跟进闭环状态机（二期）
