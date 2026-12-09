"""db 套件：数据库结构与测试数据检查。默认跳过，需 RUN_DB_TESTS=1。

安全约束：
1. 只在 .env 的 MYSQL_DATABASE 指向测试库时执行；
2. 造数使用 SELFTEST- 前缀，重复执行不会产生重复记录；
3. 不发通知、不启动外呼。
"""

from __future__ import annotations

import unittest

import pymysql

from test._common import DATA_DIR, REQUIRED_TABLES, opt_in, read_env

TEST_RECORD_ID = "SELFTEST-20261127-001"
TEST_SUBJECT_KEY = "44444444-4444-4444-8444-444444444444"
TEST_PHONE = "13900009999"

ASR = (
    "[机器人] 您好，想跟您确认一下保养时间。\n"
    "[客户] 我下个月保养到期，想约个时间到店。\n"
    "[客户] 周四下午两点可以，别给我发短信。"
)


def connect() -> pymysql.connections.Connection:
    env = read_env()
    database = str(env.get("MYSQL_DATABASE", "")).strip()
    if not database:
        raise RuntimeError(".env 缺少 MYSQL_DATABASE")
    return pymysql.connect(
        host=str(env.get("MYSQL_HOST", "127.0.0.1")).strip(),
        port=int(str(env.get("MYSQL_PORT", "3306")).strip() or 3306),
        user=str(env.get("MYSQL_USER", "root")).strip(),
        password=str(env.get("MYSQL_PASSWORD", "")).strip(),
        database=database,
        charset="utf8mb4",
        connect_timeout=10,
        autocommit=False,
    )


def table_columns(cur: pymysql.cursors.Cursor, table: str) -> set[str]:
    cur.execute(f"SHOW COLUMNS FROM `{table}`")
    return {str(row[0]) for row in cur.fetchall()}


def table_indexes(cur: pymysql.cursors.Cursor, table: str) -> set[str]:
    cur.execute(f"SHOW INDEX FROM `{table}`")
    return {str(row[2]) for row in cur.fetchall()}


def load_seed_statements() -> list[str]:
    sql_path = DATA_DIR / "seed_call_record.sql"
    text = sql_path.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if not line.strip().startswith("--")]
    statements = [item.strip() for item in "\n".join(lines).split(";") if item.strip()]
    if len(statements) != 2:
        raise RuntimeError(f"造数 SQL 应为 2 条，实际 {len(statements)} 条")
    return statements


def ensure_subject(cur: pymysql.cursors.Cursor) -> str:
    """确保测试主体联系人存在，返回本地 subject_key（UUID）。

    Core 不含行业档案表，测试主体只落在公共联系人表。
    """
    cur.execute(
        """INSERT INTO customer_contact
           (subject_key, phone, phone_type, phone_source, contact_name, is_primary, source_channel)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON DUPLICATE KEY UPDATE subject_key=VALUES(subject_key), contact_name=VALUES(contact_name)""",
        (TEST_SUBJECT_KEY, TEST_PHONE, "MOBILE", "MANUAL", "测试联系人", 1, "MANUAL"),
    )
    return TEST_SUBJECT_KEY


def seed_call_and_brief() -> tuple[int, int]:
    """幂等写入 1 条测试通话 + 1 条待分析任务，返回 (call_id, brief_id)。"""
    statements = load_seed_statements()
    conn = connect()
    try:
        with conn.cursor() as cur:
            subject_key = ensure_subject(cur)
            values = (
                TEST_RECORD_ID,
                subject_key,
                "测试客户",
                TEST_PHONE,
                ASR,
                "[机器人] 您好，想跟您确认一下保养时间。",
                "[客户] 周四下午两点可以，别给我发短信。",
            )
            cur.execute(statements[0], values)
            cur.execute(statements[1], (TEST_RECORD_ID, subject_key))
            cur.execute("SELECT id FROM call_record WHERE record_id=%s", (TEST_RECORD_ID,))
            call_row = cur.fetchone()
            cur.execute("SELECT id FROM lead_brief WHERE record_id=%s", (TEST_RECORD_ID,))
            brief_row = cur.fetchone()
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    if not call_row or not brief_row:
        raise RuntimeError("造数后未查到 call_record / lead_brief")
    return int(call_row[0]), int(brief_row[0])


@unittest.skipUnless(opt_in("RUN_DB_TESTS"), "需 RUN_DB_TESTS=1 显式开启")
class DbSchemaTest(unittest.TestCase):
    def test_required_tables(self) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SHOW TABLES")
                existing = {str(row[0]) for row in cur.fetchall()}
        finally:
            conn.close()
        missing = sorted(set(REQUIRED_TABLES) - existing)
        self.assertEqual(missing, [], f"缺少表：{missing}；请执行 sql/000_init_db.py 及后续迁移")

    def test_test_database_name(self) -> None:
        env = read_env()
        database = str(env.get("MYSQL_DATABASE", "")).strip().lower()
        self.assertNotIn(database, {"agent_calling", "prod", "production"})
        self.assertIn("test", database, "MYSQL_DATABASE 看起来不是测试库，拒绝执行 db 套件")

    def test_subject_profile_schema(self) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                subject_cols = table_columns(cur, "subject")
                self.assertIn("version", subject_cols)
                self.assertNotIn("subject_type", subject_cols)

                profile_cols = table_columns(cur, "subject_profile_data")
                self.assertIn("custom_fields", profile_cols)

                definition_cols = table_columns(cur, "profile_field_definition")
                self.assertIn("version", definition_cols)
                self.assertIn("field_key", definition_cols)

                subject_indexes = table_indexes(cur, "subject")
                self.assertIn("uk_subject_key", subject_indexes)
                self.assertIn("uk_version_external", subject_indexes)

                definition_indexes = table_indexes(cur, "profile_field_definition")
                self.assertIn("uk_version_field", definition_indexes)
        finally:
            conn.close()

    def test_import_batch_version_column(self) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                columns = table_columns(cur, "import_batch")
        finally:
            conn.close()
        self.assertIn("version", columns)
        self.assertNotIn("subject_type", columns)

    def test_demo_field_definitions(self) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM `profile_field_definition` "
                    "WHERE `version` = %s AND `is_enabled` = 1",
                    ("DEMO_V1",),
                )
                count = int(cur.fetchone()[0] or 0)
        finally:
            conn.close()
        self.assertGreaterEqual(count, 5, "DEMO_V1 字段定义不足 5 条")


@unittest.skipUnless(opt_in("RUN_DB_TESTS"), "需 RUN_DB_TESTS=1 显式开启")
class SeedDataTest(unittest.TestCase):
    def test_seed_call_and_brief(self) -> None:
        seed_call_and_brief()

    def test_seed_is_idempotent(self) -> None:
        seed_call_and_brief()
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM call_record WHERE record_id=%s", (TEST_RECORD_ID,))
                call_count = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM lead_brief WHERE record_id=%s", (TEST_RECORD_ID,))
                brief_count = int(cur.fetchone()[0])
        finally:
            conn.close()
        self.assertEqual(call_count, 1, f"call_record 重复：{call_count}")
        self.assertEqual(brief_count, 1, f"lead_brief 重复：{brief_count}")


@unittest.skipUnless(
    opt_in("RUN_DB_TESTS") and opt_in("ALLOW_CLEANUP"),
    "需 RUN_DB_TESTS=1 且 ALLOW_CLEANUP=1 显式开启",
)
class CleanupTest(unittest.TestCase):
    def test_cleanup_selftest_rows(self) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM agent_analysis WHERE record_id=%s", (TEST_RECORD_ID,))
                cur.execute("DELETE FROM lead_brief WHERE record_id=%s", (TEST_RECORD_ID,))
                cur.execute("DELETE FROM call_record WHERE record_id=%s", (TEST_RECORD_ID,))
                cur.execute("DELETE FROM customer_contact WHERE phone=%s", (TEST_PHONE,))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
