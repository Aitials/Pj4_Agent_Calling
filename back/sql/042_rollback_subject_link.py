"""042 回滚：删除 job_subject_map 与 call_record 主体关联状态列。

注意：状态列删除后，待关联信息只保留在 subject_key 与 credit_code 中。

用法：
    .venv\\Scripts\\python.exe sql\\042_rollback_subject_link.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "sql"))

import pymysql  # noqa: E402

from app.core.config import get_env  # noqa: E402
from _subject_key_fix_lib import (  # noqa: E402
    columns,
    drop_index,
    ensure_migration_log,
    log_done,
    log_failed,
    log_start,
)

VERSION = "042-rollback"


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
            print("=== 042 回滚开始 ===")
            ensure_migration_log(cur)
            conn.commit()
            log_id = log_start(cur, VERSION, "subject_link.rollback")

            cur.execute(
                "SELECT COUNT(*) AS c FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='job_subject_map'"
            )
            if int(cur.fetchone()["c"] or 0):
                cur.execute("DROP TABLE `job_subject_map`")
                print("  - 已删除 job_subject_map")

            cols = columns(cur, "call_record")
            drop_index(cur, "call_record", "idx_subject_link")
            if "subject_link_source" in cols:
                cur.execute("ALTER TABLE `call_record` DROP COLUMN `subject_link_source`")
                print("  - call_record 删除 subject_link_source")
            if "subject_link_note" in cols:
                cur.execute("ALTER TABLE `call_record` DROP COLUMN `subject_link_note`")
                print("  - call_record 删除 subject_link_note")
            if "subject_link_status" in cols:
                cur.execute("ALTER TABLE `call_record` DROP COLUMN `subject_link_status`")
                print("  - call_record 删除 subject_link_status")

            log_done(cur, log_id)
        conn.commit()
        print("=== 042 回滚完成 ===")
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
        print(f"\n[042 回滚失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
