"""039 回滚：先把黑名单数据导出并校验落盘，再删除两张表。

安全顺序（不可调换）：
    1. 只读导出 subject_blocklist / phone_blocklist 全量数据
    2. 写入临时 JSON → 回读校验行数 → 原子替换为正式文件 → 再次校验
    3. 确认导出文件可用后，才 DROP 两张表
    4. 记录回滚成功

任何一步失败都不会删除表；导出文件已存在时可据此人工恢复。

用法：
    .venv\\Scripts\\python.exe sql\\039_rollback_blocklists.py
"""

from __future__ import annotations

import json
import os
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
TABLES = ("subject_blocklist", "phone_blocklist")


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


def table_exists(cur, table: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s",
        (table,),
    )
    return int(cur.fetchone()["c"] or 0) > 0


def dump_tables(cur) -> dict:
    """只读导出，不修改数据库。"""
    export = {"captured_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    for table in TABLES:
        if table_exists(cur, table):
            cur.execute(f"SELECT * FROM `{table}` ORDER BY `id`")
            export[table] = list(cur.fetchall())
            print(f"  - 已读取 {table}（{len(export[table])} 行）")
        else:
            export[table] = []
            print(f"  = {table} 不存在，按空表导出")
    return export


def write_and_verify(export: dict, out: Path) -> None:
    """写临时文件 → 回读校验 → 原子替换 → 再校验正式文件。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    payload = json.dumps(export, ensure_ascii=False, indent=2, default=str)
    tmp.write_text(payload, encoding="utf-8")

    # 回读临时文件，确认行数与内存数据一致
    if not tmp.exists() or tmp.stat().st_size == 0:
        raise RuntimeError(f"导出临时文件不存在或为空：{tmp}")
    loaded = json.loads(tmp.read_text(encoding="utf-8"))
    for table in TABLES:
        expected = len(export.get(table) or [])
        actual = len(loaded.get(table) or [])
        if expected != actual:
            raise RuntimeError(f"{table} 导出校验失败：内存 {expected} 行，文件 {actual} 行")

    os.replace(tmp, out)

    # 再校验正式文件可读、行数一致
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"正式导出文件不存在或为空：{out}")
    final = json.loads(out.read_text(encoding="utf-8"))
    for table in TABLES:
        expected = len(export.get(table) or [])
        actual = len(final.get(table) or [])
        if expected != actual:
            raise RuntimeError(f"{table} 正式文件校验失败：内存 {expected} 行，文件 {actual} 行")
    print(f"  ✓ 导出文件已落盘并通过校验：{out}（{out.stat().st_size} 字节）")


def main() -> int:
    if not build_config()["password"]:
        print("缺少 MYSQL_PASSWORD，请在 .env 中配置")
        return 1
    conn = pymysql.connect(**build_config(), cursorclass=pymysql.cursors.DictCursor)
    log_id = 0
    out = OUT_DIR / "039_rollback_export.json"
    try:
        with conn.cursor() as cur:
            print("=== 039 回滚开始 ===")
            ensure_migration_log(cur)
            conn.commit()
            log_id = log_start(cur, VERSION, "blocklists.export_then_drop")

            export = dump_tables(cur)
            write_and_verify(export, out)

            dropped = []
            for table in TABLES:
                if table_exists(cur, table):
                    cur.execute(f"DROP TABLE `{table}`")
                    dropped.append(table)
                    print(f"  - 已删除 {table}")
                else:
                    print(f"  = {table} 不存在，跳过删除")

            log_done(
                cur,
                log_id,
                {
                    "export": str(out),
                    "counts": {table: len(export.get(table) or []) for table in TABLES},
                    "dropped": dropped,
                },
            )
        conn.commit()
        print(f"导出文件：{out}")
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
        print("未删除任何表；请检查导出文件后重试。")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
