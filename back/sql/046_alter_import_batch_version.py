"""046：import_batch.subject_type 统一改名为 version。

用途：
    阶段 1 把导入批次的档案版本字段统一为 version，新装库由 004 直接建 version；
    存量库执行本脚本完成重命名，并写入 schema_migration_log。

用法：
    .venv\\Scripts\\python.exe sql\\046_alter_import_batch_version.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "sql"))

import pymysql  # noqa: E402
from pymysql.cursors import DictCursor  # noqa: E402

from app.core.config import get_env  # noqa: E402
from _subject_key_fix_lib import (  # noqa: E402
    columns,
    ensure_migration_log,
    log_done,
    log_failed,
    log_start,
    table_exists,
)

VERSION = "046"


def build_config() -> dict:
    return {
        "host": get_env("MYSQL_HOST", "127.0.0.1").strip() or "127.0.0.1",
        "port": int(get_env("MYSQL_PORT", "3306").strip() or 3306),
        "user": get_env("MYSQL_USER", "root").strip() or "root",
        "password": get_env("MYSQL_PASSWORD"),
        "database": get_env("MYSQL_DATABASE").strip(),
        "charset": "utf8mb4",
        "connect_timeout": 10,
        "cursorclass": DictCursor,
    }


def migrate(cur) -> dict:
    log_id = log_start(cur, VERSION, "import_batch.version")
    try:
        if not table_exists(cur, "import_batch"):
            print("  = import_batch 不存在，跳过")
            log_done(cur, log_id, {"skipped": True, "reason": "table_missing"})
            return {"skipped": True, "reason": "table_missing"}

        cols = columns(cur, "import_batch")
        has_type = "subject_type" in cols
        has_version = "version" in cols

        if has_version and not has_type:
            print("  = import_batch 已是 version，跳过")
            log_done(cur, log_id, {"skipped": True, "reason": "already_version"})
            return {"skipped": True, "reason": "already_version"}

        if has_type and not has_version:
            cur.execute(
                "ALTER TABLE `import_batch` "
                "CHANGE COLUMN `subject_type` `version` VARCHAR(32) NOT NULL "
                "COMMENT '档案版本：DEMO_V1/QICHACHA_V1/VEHICLE_V1'"
            )
            print("  - import_batch.subject_type → version")
            log_done(cur, log_id, {"renamed": True})
            return {"renamed": True}

        if has_type and has_version:
            cur.execute(
                "UPDATE `import_batch` SET `version` = `subject_type` "
                "WHERE `version` IS NULL OR `version` = ''"
            )
            cur.execute("ALTER TABLE `import_batch` DROP COLUMN `subject_type`")
            print("  - import_batch 合并 subject_type 到 version，并删除旧列")
            log_done(cur, log_id, {"merged": True})
            return {"merged": True}

        cur.execute(
            "ALTER TABLE `import_batch` ADD COLUMN `version` VARCHAR(32) NOT NULL "
            "DEFAULT 'LEGACY' COMMENT '档案版本：DEMO_V1/QICHACHA_V1/VEHICLE_V1' "
            "AFTER `subject_count`"
        )
        print("  + import_batch 新增 version")
        log_done(cur, log_id, {"added": True})
        return {"added": True}
    except Exception as exc:
        log_failed(cur, log_id, str(exc))
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="046 import_batch.version 迁移")
    parser.parse_args()

    config = build_config()
    if not config["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    if not config["database"]:
        print("缺少 MYSQL_DATABASE，请在 .env 中配置")
        return 1

    conn = pymysql.connect(**config)
    try:
        with conn.cursor() as cur:
            print("=== 046 import_batch.version 迁移开始 ===")
            ensure_migration_log(cur)
            conn.commit()

            result = migrate(cur)
            conn.commit()

            print(json.dumps(result, ensure_ascii=False, indent=2))
            print("=== 046 完成 ===")
            return 0
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        try:
            with conn.cursor() as cur:
                ensure_migration_log(cur)
                cur.execute(
                    "INSERT INTO `schema_migration_log` "
                    "(`version`,`step`,`status`,`finished_at`,`error`) "
                    "VALUES (%s,'migration','FAILED',NOW(),%s)",
                    (VERSION, str(exc)[:4000]),
                )
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
        print(f"\n[046 失败] {type(exc).__name__}: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
