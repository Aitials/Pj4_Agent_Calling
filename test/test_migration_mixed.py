"""038 混合迁移状态演练。

覆盖场景：
    - customer_contact / dispatch_notice 处于“旧 036 中间态”：只有 subject_key 且值仍是信用代码
    - call_record 已经是 UUID 目标态：同时有 credit_code + subject_key
    - lead_brief / agent_analysis 仍是旧结构：只有 credit_code
    - customer_profile 只有 credit_code，没有 subject_key
    - 号码级孤儿、仅 subject_key 的新代码记录

验证点：
    - 038 能把三种状态统一纠偏到 UUID 结构
    - 映射错位会被识别为异常，而不是混进“正常未关联”
    - 038 可重复执行；第二次执行不改变数据
    - 错误映射时 038 返回非 0，并在审计中给出 mismatch

需要 RUN_DB_TESTS=1；测试会创建并删除独立库 agent_calling_mixed_test。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from test._common import PROJECT_ROOT, opt_in, python_exe, read_env

SCRATCH_DB = "agent_calling_mixed_test"
E1 = "91110000MA00000001"
E2 = "91110000MA00000002"
ORPHAN = "91110000MA00000009"
UUID_A = "AAAAAAAA-BBBB-4CCC-8DDD-EEEEEEEEEEEE"
WRONG = "FFFFFFFF-FFFF-4FFF-8FFF-FFFFFFFFFFFF"

SETUP_SQL = [
    """
    CREATE TABLE `customer_profile` (
      `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      `credit_code` VARCHAR(32) NOT NULL,
      `company_name` VARCHAR(128) DEFAULT NULL,
      `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY (`id`),
      UNIQUE KEY `uk_credit_code` (`credit_code`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE `customer_contact` (
      `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      `subject_key` VARCHAR(32) NOT NULL,
      `phone` VARCHAR(32) NOT NULL,
      `is_primary` TINYINT NOT NULL DEFAULT 0,
      `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY (`id`),
      UNIQUE KEY `uk_phone` (`phone`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE `call_record` (
      `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      `record_id` VARCHAR(64) NOT NULL,
      `credit_code` VARCHAR(32) DEFAULT NULL,
      `subject_key` VARCHAR(36) DEFAULT NULL,
      `call_time` DATETIME DEFAULT NULL,
      PRIMARY KEY (`id`),
      UNIQUE KEY `uk_record` (`record_id`),
      KEY `idx_credit_time` (`credit_code`, `call_time`),
      KEY `idx_subject_time` (`subject_key`, `call_time`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE `lead_brief` (
      `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      `record_id` VARCHAR(64) NOT NULL,
      `credit_code` VARCHAR(32) NOT NULL,
      PRIMARY KEY (`id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE `agent_analysis` (
      `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      `record_id` VARCHAR(64) NOT NULL,
      `credit_code` VARCHAR(32) NOT NULL,
      PRIMARY KEY (`id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE `dispatch_notice` (
      `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      `subject_key` VARCHAR(32) NOT NULL,
      `company_name` VARCHAR(128) DEFAULT NULL,
      PRIMARY KEY (`id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE `import_batch` (
      `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
      `batch_no` VARCHAR(32) DEFAULT NULL,
      `company_count` INT UNSIGNED NOT NULL DEFAULT 0,
      PRIMARY KEY (`id`)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    f"INSERT INTO `customer_profile` (`credit_code`,`company_name`) VALUES ('{E1}','混合测试企业一'),('{E2}','混合测试企业二')",
    f"INSERT INTO `customer_contact` (`subject_key`,`phone`,`is_primary`) VALUES ('{E1}','13800000001',1),('{E2}','13800000002',0)",
    f"INSERT INTO `call_record` (`record_id`,`credit_code`,`subject_key`) VALUES "
    f"('MIX-R1','{E1}',NULL),"
    f"('MIX-R4','{ORPHAN}',NULL),"
    f"('MIX-R5',NULL,'{UUID_A}'),"
    f"('MIX-R6','{E2}','')",
    f"INSERT INTO `lead_brief` (`record_id`,`credit_code`) VALUES ('MIX-B1','{E2}')",
    f"INSERT INTO `agent_analysis` (`record_id`,`credit_code`) VALUES ('MIX-A1','{E1}')",
    f"INSERT INTO `dispatch_notice` (`subject_key`,`company_name`) VALUES ('{E1}','混合测试企业一')",
    "INSERT INTO `import_batch` (`batch_no`,`company_count`) VALUES ('MIX-BATCH',2)",
]


def env_config() -> dict:
    env = read_env()
    return {
        "host": str(env.get("MYSQL_HOST", "127.0.0.1")).strip(),
        "port": int(str(env.get("MYSQL_PORT", "3306")).strip() or 3306),
        "user": str(env.get("MYSQL_USER", "root")).strip(),
        "password": str(env.get("MYSQL_PASSWORD", "")).strip(),
    }


def connect(database: str | None = None):
    import pymysql

    return pymysql.connect(
        **env_config(),
        database=database,
        charset="utf8mb4",
        connect_timeout=10,
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
    )


def run_script(script: str) -> tuple[int, str]:
    env = dict(os.environ)
    env["MYSQL_DATABASE"] = SCRATCH_DB
    proc = subprocess.run(
        [python_exe(), str(PROJECT_ROOT / script)],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        env=env,
        check=False,
    )
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()


def rebuild_scratch() -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{SCRATCH_DB}`")
            cur.execute(
                f"CREATE DATABASE `{SCRATCH_DB}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
            )
    finally:
        conn.close()
    conn = connect(SCRATCH_DB)
    try:
        with conn.cursor() as cur:
            for stmt in SETUP_SQL:
                cur.execute(stmt)
    finally:
        conn.close()


def fetch_all(sql: str, params: tuple = ()) -> list[dict]:
    conn = connect(SCRATCH_DB)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())
    finally:
        conn.close()


def index_map(table: str) -> dict[str, tuple[str, ...]]:
    rows = fetch_all(
        "SELECT INDEX_NAME, COLUMN_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s ORDER BY INDEX_NAME, SEQ_IN_INDEX",
        (SCRATCH_DB, table),
    )
    result: dict[str, list[str]] = {}
    for row in rows:
        result.setdefault(row["INDEX_NAME"], []).append(row["COLUMN_NAME"])
    return {name: tuple(cols) for name, cols in result.items()}


def audit_file() -> dict:
    path = PROJECT_ROOT / "state" / "migrations" / "20261204_fix" / f"038_audit_{SCRATCH_DB}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@unittest.skipUnless(opt_in("RUN_DB_TESTS"), "需 RUN_DB_TESTS=1 显式开启")
class MixedStateMigrationsTest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(f"DROP DATABASE IF EXISTS `{SCRATCH_DB}`")
        finally:
            conn.close()

    def test_mixed_state_migration_and_idempotency(self) -> None:
        rebuild_scratch()

        code, output = run_script("sql/038_rework_subject_key.py")
        self.assertEqual(code, 0, f"038 执行失败：\n{output}")

        profiles = {
            row["credit_code"]: row["subject_key"]
            for row in fetch_all("SELECT credit_code, subject_key FROM customer_profile")
        }
        self.assertEqual(len(profiles), 2)
        for credit, subject in profiles.items():
            self.assertEqual(len(str(subject)), 36, f"{credit} 的 subject_key 不是 UUID")

        contacts = fetch_all(
            "SELECT phone, credit_code, subject_key FROM customer_contact ORDER BY phone"
        )
        self.assertEqual(len(contacts), 2)
        for row in contacts:
            self.assertEqual(row["subject_key"], profiles[row["credit_code"]])
            self.assertEqual(len(str(row["subject_key"])), 36)
        self.assertIn("uk_subject_phone", index_map("customer_contact"))

        calls = {
            row["record_id"]: row
            for row in fetch_all(
                "SELECT record_id, credit_code, subject_key FROM call_record"
            )
        }
        self.assertEqual(calls["MIX-R1"]["subject_key"], profiles[E1])
        self.assertEqual(calls["MIX-R6"]["subject_key"], profiles[E2])
        self.assertEqual(calls["MIX-R5"]["subject_key"], UUID_A)
        self.assertIsNone(calls["MIX-R4"]["subject_key"])
        self.assertEqual(calls["MIX-R4"]["credit_code"], ORPHAN)

        brief = fetch_all("SELECT subject_key FROM lead_brief WHERE record_id='MIX-B1'")[0]
        analysis = fetch_all(
            "SELECT subject_key FROM agent_analysis WHERE record_id='MIX-A1'"
        )[0]
        notice = fetch_all(
            "SELECT subject_key, credit_code, subject_name FROM dispatch_notice"
        )[0]
        self.assertEqual(brief["subject_key"], profiles[E2])
        self.assertEqual(analysis["subject_key"], profiles[E1])
        self.assertEqual(notice["subject_key"], profiles[E1])
        self.assertEqual(notice["credit_code"], E1)
        self.assertEqual(notice["subject_name"], "混合测试企业一")

        batch = fetch_all("SELECT subject_count, subject_type FROM import_batch")[0]
        self.assertEqual(int(batch["subject_count"]), 2)

        audit = audit_file()["tables"]
        call_audit = audit["call_record"]
        self.assertEqual(call_audit["mismatch"], 0)
        self.assertEqual(call_audit["bad_length"], 0)
        self.assertEqual(call_audit["pending_backfill"], 0)
        self.assertEqual(call_audit["unclassified"], 0)
        self.assertEqual(call_audit["linked"], 2)
        self.assertEqual(call_audit["missing_profile"], 1)
        self.assertEqual(call_audit["subject_only"], 1)
        self.assertEqual(call_audit["unlinked_normal"], 0)

        code, output = run_script("sql/037_backfill_subject_type.py")
        self.assertEqual(code, 0, f"037 对账失败：\n{output}")
        self.assertIn("分类无遗漏", output)

        before = fetch_all(
            "SELECT record_id, subject_key FROM call_record ORDER BY record_id"
        )
        code, output = run_script("sql/038_rework_subject_key.py")
        self.assertEqual(code, 0, f"038 重复执行失败：\n{output}")
        after = fetch_all(
            "SELECT record_id, subject_key FROM call_record ORDER BY record_id"
        )
        self.assertEqual(before, after, "038 重复执行改变了数据")

    def test_mismatch_is_anomaly_not_normal_unlinked(self) -> None:
        rebuild_scratch()
        code, output = run_script("sql/038_rework_subject_key.py")
        self.assertEqual(code, 0, f"038 首次执行失败：\n{output}")

        conn = connect(SCRATCH_DB)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE `call_record` SET `subject_key`=%s WHERE `record_id`='MIX-R1'",
                    (WRONG,),
                )
        finally:
            conn.close()

        code, output = run_script("sql/038_rework_subject_key.py")
        self.assertEqual(code, 1, f"038 应识别映射错位并失败：\n{output}")
        self.assertIn("主体映射异常", output)

        call_audit = audit_file()["tables"]["call_record"]
        self.assertEqual(call_audit["mismatch"], 1)
        self.assertEqual(call_audit["unclassified"], 0)
        self.assertEqual(
            call_audit["linked"] + call_audit["missing_profile"] + call_audit["subject_only"]
            + call_audit["unlinked_normal"] + call_audit["mismatch"]
            + call_audit["pending_backfill"] + call_audit["bad_length"],
            call_audit["rows"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
