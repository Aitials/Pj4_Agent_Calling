# Pj4 Agent Calling — AI 外呼获客助手

基于 LangChain 的 AI 外呼获客助手：支持**飞书 / 企业微信 / 钉钉**三个渠道，机器人负责主体查询、外呼任务状态查询与启停；一知 AICC 负责外呼与通话回收；高意向通话经 AI 分析后自动派单给销售，并同步到对应渠道的待办与通知。

项目采用「公共 Core + 行业适配器」结构：公共层负责 Agent、外呼、通话、分析、派单、通知与黑名单；行业档案通过 `app/profiles` 下的适配器接入。当前 `master` 内置 **BASIC 最小模板**（一个号码一个主体），企业版与汽车版分别在独立分支维护。

## 目录结构

```
├── app/
│   ├── agents/                   # base_agent（对话主 Agent）+ customer_agent（分析子 Agent）
│   ├── callback/                 # 一知回调接收（FastAPI + 签名校验 + 解密 + 解析）
│   ├── cards/                    # 渠道卡片：feishu / wecom / dingtalk
│   ├── channels/                 # 渠道长连接：feishu / wecom / dingtalk
│   ├── clients/                  # 外部平台客户端：一知 / 飞书 / 企微 / 钉钉
│   ├── core/                     # 配置、缓存、枚举、主体 ID、公共黑名单
│   ├── db/                       # MySQL 连接
│   ├── flows/                    # 多步交互流程（外呼任务查询 / 启动 / 暂停）
│   ├── profiles/                 # 行业适配器
│   │   ├── base.py               # SubjectAdapter 统一契约
│   │   ├── registry.py           # 适配器注册表（NONE / BASIC）
│   │   ├── none_adapter.py       # 纯公共 Core 空适配器
│   │   └── basic/                # BASIC 最小模板适配器与档案仓储
│   ├── repositories/             # 公共数据访问：联系人、通话、派单、分析、简报
│   ├── router/                   # 消息路由（渠道 → Agent）
│   ├── schemas/                  # Pydantic 数据模型
│   ├── services/                 # 业务编排：同步、入库、意向判定、分析、派单、简报
│   └── tools/                    # LangChain @tool 层（按渠道注入）
├── scripts/                      # 常驻进程与运维脚本
├── sql/                          # 建表与迁移脚本
├── test/                         # 测试套件（run_all.py 统一入口）
├── state/                        # 运行时状态：日志 / 简报 / 转写（gitignore）
├── main.py                       # 终端单轮入口（无记忆）
├── run_feishu.py                 # 飞书长连接入口
├── run_wecom.py                  # 企业微信长连接入口
├── run_dingtalk.py               # 钉钉长连接入口
└── requirements.txt
```

## 快速开始

```powershell
# 1. 克隆 & 创建虚拟环境（必须使用项目 .venv）
git clone git@github.com:Aitials/Pj4_Agent_Calling.git
cd Pj4_Agent_Calling
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 2. 复制模板并填写真实值（.env 已 gitignore）
copy .env.example .env

# 3. 初始化 MySQL 业务库（执行 sql/ 下所有 0*.sql，含 BASIC 档案表）
.venv\Scripts\python.exe sql\000_init_db.py
# 需要重建时加 --recreate（旧表删除，数据不保留）

# 4. 按顺序执行后续 .py 迁移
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
.venv\Scripts\python.exe sql\036_decouple_public_subject_key.py
.venv\Scripts\python.exe sql\037_backfill_subject_type.py
.venv\Scripts\python.exe sql\038_rework_subject_key.py
.venv\Scripts\python.exe sql\039_create_blocklists.py
.venv\Scripts\python.exe sql\042_add_subject_link.py

# 5. 初始化 PostgreSQL 记忆库（checkpoint 表由程序启动时自动创建）
psql -U postgres -c "CREATE DATABASE agent_calling_memory;"

# 6. 终端单轮测试（无记忆，仅验证模型与工具链路）
.venv\Scripts\python.exe main.py "查一下主体 13800001111"

# 7. 启动渠道长连接（三选一，CHANNEL 需与之一致）
.venv\Scripts\python.exe run_feishu.py
.venv\Scripts\python.exe run_wecom.py
.venv\Scripts\python.exe run_dingtalk.py
```

### 外呼链路常驻进程

```powershell
# 轮询一知通话记录 → 入库 → 派单（默认 60 秒一轮）
.venv\Scripts\python.exe scripts\run_sync.py --interval 60

# AI 分析 + 派单裁决（默认 10 秒扫描一次）
.venv\Scripts\python.exe scripts\run_analyzer.py --interval 10

# 飞书 / 钉钉派单通知（企微通知由 run_wecom 内嵌 worker 代发）
.venv\Scripts\python.exe scripts\run_notifier.py --interval 5

# 一知回调接收（可选；需公网 HTTPS 入口）
.venv\Scripts\python.exe scripts\run_callback.py
```

调试时可加 `--once` 只跑一轮。

## 配置说明

必填项见 `.env.example`：

```ini
LLM_API_KEY=
CHANNEL=feishu                 # feishu / wecom / dingtalk，需与聊天进程一致
PROFILE_TYPE=BASIC             # BASIC / NONE；其他行业由对应分支提供

MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=
MYSQL_DATABASE=agent_calling

PG_DATABASE=agent_calling_memory
PG_PASSWORD=
```

渠道凭证、一知 AICC、Redis 等可选配置见 `.env.example`。Redis 不可用时缓存自动降级。

## 测试

统一使用 unittest，通过 `test/run_all.py` 运行：

```powershell
# 默认 fast 套件（编译检查 + 离线自检 + 配置校验 + 单测）
.venv\Scripts\python.exe -m test.run_all

# 指定套件，逗号分隔
.venv\Scripts\python.exe -m test.run_all --suite fast,db

# 列出所有套件与用例
.venv\Scripts\python.exe -m test.run_all --list
```

| 套件 | 内容 | 开启条件 |
|---|---|---|
| `fast` | 编译检查、离线自检、配置校验、适配器与卡片单测 | 默认开启 |
| `db` | 数据库结构与业务流程校验 | `RUN_DB_TESTS=1`，且必须指向测试库 |
| `integration` | 端到端流水线单轮演练 | `RUN_INTEGRATION_TESTS=1` |
| `channels` | 三渠道连通性测试 | `RUN_CHANNEL_TESTS=1` |

## 安全约定

- `.env`、`state/`、`AI messages/`、`.idea/` 均已 gitignore
- 数据库密码、渠道密钥只写 `.env`，不提交仓库
