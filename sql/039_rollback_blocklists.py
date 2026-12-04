"""039 回滚：导出黑名单表数据后删除两张表。

用法：
    .venv\\Scripts\\python.exe sql\\039_rollback_blocklists.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "sql"))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402
from _subject_key_fix_lib import (  # noqa: E402
    ensure_migration_log,
    log_done,
    log_failed,
    log_start,
)

VERSION = "039-rollback"
OUT_DIR = PROJECT_ROOT / "state" / "migrations" / "20261204_fix"


def build_config() -> dict:
    return {
        "host": get_env("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        "port": int(get_env("MYSQL_PORT", "3306").strip() or 3306),
        "user": get_env("MYSQL_USER", "root").strip() or "root",
        "password": get_env("MYSQL_PASSWORD"),
        "database": get_env("MYSQL_DATABASE").strip(),
        "charset": "utf8mb4",
        "connect_timeout": 10,
    }


def main() -> int:
    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    log_id = 0
    try:
        with conn.cursor() as cur:
            print("=== 039 回滚开始 ===")
            ensure_migration_log(cur)
            conn.commit()
            log_id = log_start(cur, VERSION, "blocklists.drop")

            export = {"captured_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
            for table in ("subject_blocklist", "phone_blocklist"):
                cur.execute(
                    "SELECT COUNT(*) AS c FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s",
                    (table,),
                )
                exists = int(cur.fetchone()["c"] or 0) > 0
                if exists:
                    cur.execute(f"SELECT * FROM `{table}`")
                    rows = list(cur.fetchall())
                    export[table] = rows
                    cur.execute(f"DROP TABLE `{table}`")
                    print(f"  - 已导出并删除 {table}（{len(rows)} 行）")
                else:
                    export[table] = []
                    print(f"  = {table} 不存在，跳过")

            OUT_DIR.mkdir(parents=True, exist_ok=True)
            out = OUT_DIR / "039_rollback_export.json"
            out.write_text(
                json.dumps(export, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
            log_done(cur, log_id, {"export": str(out)})
        conn.commit()
        print(f"导出文件：{OUT_DIR / '039_rollback_export.json'}")
        print("=== 039 回滚完成 ===")
        return 0
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        try:
            with conn.cursor() as cur:
                if log_id:
                    log_failed(cur, log_id, str(exc))
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
        print(f"\n[039 回滚失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
