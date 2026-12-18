"""测试公共工具：路径、解释器、命令执行、.env 读取与结果打印。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]  # back/：代码与 scripts/sql 根
REPO_ROOT = Path(__file__).resolve().parents[2]     # 项目根：.env / .venv 所在
TEST_ROOT = Path(__file__).resolve().parent
DATA_DIR = TEST_ROOT / "data"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

SELFTESTS = (
    "selftest_analysis_validation.py",
    "selftest_callback.py",
    "selftest_card_first_wins.py",
    "selftest_dingtalk_cards.py",
    "selftest_dingtalk_stream.py",
    "selftest_stage6_dispatch.py",
    "selftest_tools_routing.py",
    "selftest_wecom_dispatch.py",
)

REQUIRED_TABLES = (
    "agent_analysis",
    "bot_analysis_rule",
    "call_record",
    "customer_contact",
    "dingtalk_user",
    "dispatch_assignee_cursor",
    "dispatch_notice",
    "feishu_user",
    "import_batch",
    "import_mapping",
    "intent_level_rule",
    "job_subject_map",
    "lead_brief",
    "llm_usage_log",
    "outbound_job",
    "phone_blocklist",
    "profile_field_definition",
    "person",
    "schema_migration_log",
    "subject",
    "subject_blocklist",
    "subject_profile_data",
    "sync_log",
    "wecom_notify_outbox",
    "wecom_user",
)


def python_exe() -> str:
    """返回项目虚拟环境解释器，找不到时回退到当前解释器。"""
    candidates = (
        REPO_ROOT / ".venv" / "Scripts" / "python.exe",
        REPO_ROOT / ".venv" / "bin" / "python",
        Path(sys.executable),
    )
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return sys.executable


def run_script(script: str, *args: str, timeout: int = 300) -> tuple[int, str]:
    """运行项目内 Python 脚本，返回 (returncode, 合并输出)。"""
    cmd = [python_exe(), str(PROJECT_ROOT / script), *args]
    return run_command(cmd, timeout=timeout)


def run_command(cmd: Iterable[str], timeout: int = 300) -> tuple[int, str]:
    """运行任意命令，返回 (returncode, 合并输出)。"""
    proc = subprocess.run(
        list(cmd),
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, output.strip()


def read_env(path: Path | None = None) -> dict[str, str]:
    """读取 .env 的 KEY=VALUE，忽略注释与空行；不打印敏感值。"""
    env_path = path or (REPO_ROOT / ".env")
    if not env_path.exists():
        return {}
    result: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        result[key.strip()] = value
    # 允许用环境变量覆盖目标库，便于在独立测试库执行 db 套件
    if os.getenv("MYSQL_DATABASE"):
        result["MYSQL_DATABASE"] = os.getenv("MYSQL_DATABASE", "")
    return result


def missing_keys(env: dict[str, str], keys: Iterable[str]) -> list[str]:
    """返回缺失或空值的键名。"""
    return [key for key in keys if not str(env.get(key, "")).strip()]


def tail(text: str, lines: int = 12) -> str:
    """截取输出末几行，便于失败时展示。"""
    parts = [item for item in text.splitlines() if item.strip()]
    return "\n".join(parts[-lines:])


def opt_in(name: str) -> bool:
    """判断某个高风险测试套件是否被显式开启。"""
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}
