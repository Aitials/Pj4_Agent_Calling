"""阶段三数据库测试：042 结构、号码一对多、黑名单独立判断。

需要 RUN_DB_TESTS=1，且 MYSQL_DATABASE 必须是测试库（名称含 test）。
"""

from __future__ import annotations

import unittest

import pymysql

from app.core import blocklist
from app.repositories import call_record_repo, job_subject_repo
from app.services import subject_link
from test._common import opt_in, read_env

SUBJECT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SUBJECT_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
SHARED_PHONE = "13900008881"
CREDIT_A = "SELFTEST-P3-A"
CREDIT_B = "SELFTEST-P3-B"


def connect():
    env = read_env()
    return pymysql.connect(
        host=str(env.get("MYSQL_HOST", "127.0.0.1")).strip(),
        port=int(str(env.get("MYSQL_PORT", "3306")).strip() or 3306),
        user=str(env.get("MYSQL_USER", "root")).strip(),
        password=str(env.get("MYSQL_PASSWORD", "")).strip(),
        database=str(env.get("MYSQL_DATABASE", "")).strip(),
        charset="utf8mb4",
        connect_timeout=10,
        autocommit=False,
        cursorclass=pymysql.cursors.DictCursor,
    )


def cleanup() -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            for sql, params in (
                (
                    "DELETE FROM `phone_blocklist` WHERE `phone_normalized` IN (%s,%s,%s)",
                    (SHARED_PHONE, "13900008882", "13900008883"),
                ),
                (
                    "DELETE FROM `subject_blocklist` WHERE `subject_key` IN (%s,%s)",
                    (SUBJECT_A, SUBJECT_B),
                ),
                (
                    "DELETE FROM `job_subject_map` WHERE `provider_job_id` = %s",
                    ("SELFTEST-P3-JOB",),
                ),
                (
                    "DELETE FROM `customer_contact` WHERE `subject_key` IN (%s,%s)",
                    (SUBJECT_A, SUBJECT_B),
                ),
                (
                    "DELETE FROM `customer_profile` WHERE `credit_code` IN (%s,%s)",
                    (CREDIT_A, CREDIT_B),
                ),
            ):
                try:
                    cur.execute(sql, params)
                except pymysql.MySQLError:
                    pass
        conn.commit()
    finally:
        conn.close()


@unittest.skipUnless(opt_in("RUN_DB_TESTS"), "需 RUN_DB_TESTS=1 显式开启")
class Phase3DbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        database = str(read_env().get("MYSQL_DATABASE", "")).lower()
        if "test" not in database:
            raise unittest.SkipTest("MYSQL_DATABASE 不是测试库，拒绝执行阶段三 db 测试")
        cleanup()

    @classmethod
    def tearDownClass(cls) -> None:
        cleanup()

    def test_042_schema_and_classification(self) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SHOW COLUMNS FROM `call_record`")
                columns = {row["Field"] for row in cur.fetchall()}
                self.assertIn("subject_link_status", columns)
                self.assertIn("subject_link_note", columns)
                cur.execute(
                    "SELECT COUNT(*) AS c FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='job_subject_map'"
                )
                self.assertEqual(int(cur.fetchone()["c"]), 1)
                cur.execute(
                    "SELECT `subject_link_status`, COUNT(*) AS c FROM `call_record` "
                    "GROUP BY `subject_link_status`"
                )
                counts = {row["subject_link_status"]: int(row["c"]) for row in cur.fetchall()}
                cur.execute("SELECT COUNT(*) AS c FROM `call_record`")
                total = int(cur.fetchone()["c"])
        finally:
            conn.close()
        self.assertEqual(sum(counts.values()), total, "状态分类必须覆盖全部通话")
        self.assertTrue(
            set(counts) <= {"LINKED", "PENDING", "UNLINKED"},
            f"出现非法状态：{set(counts) - {'LINKED', 'PENDING', 'UNLINKED'}}",
        )

    def test_phone_one_to_many_pending(self) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                for key, credit, name in (
                    (SUBJECT_A, CREDIT_A, "阶段三测试企业A"),
                    (SUBJECT_B, CREDIT_B, "阶段三测试企业B"),
                ):
                    cur.execute(
                        "INSERT INTO `customer_profile` "
                        "(`subject_key`,`credit_code`,`company_name`,`source_channel`) "
                        "VALUES (%s,%s,%s,'MANUAL') "
                        "ON DUPLICATE KEY UPDATE `company_name`=VALUES(`company_name`)",
                        (key, credit, name),
                    )
                    cur.execute(
                        "INSERT INTO `customer_contact` "
                        "(`subject_key`,`phone`,`phone_type`,`source_channel`) "
                        "VALUES (%s,%s,'MOBILE','MANUAL') "
                        "ON DUPLICATE KEY UPDATE `phone`=VALUES(`phone`)",
                        (key, SHARED_PHONE),
                    )
            conn.commit()
        finally:
            conn.close()

        keys = call_record_repo.find_subject_keys_by_phone(SHARED_PHONE)
        self.assertEqual(sorted(keys), sorted([SUBJECT_A, SUBJECT_B]))
        self.assertIsNone(
            call_record_repo.find_subject_key_by_phone(SHARED_PHONE),
            "旧兼容函数在多主体时必须返回 None，不能随机选一个",
        )
        subject_key, status, note = subject_link.resolve({}, SHARED_PHONE)
        self.assertIsNone(subject_key)
        self.assertEqual(status, subject_link.PENDING)
        self.assertIn("2 个主体", note or "")

    def test_blocklist_independent(self) -> None:
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO `subject_blocklist` (`subject_key`,`reason`) "
                    "VALUES (%s,'测试主体拉黑')",
                    (SUBJECT_A,),
                )
                cur.execute(
                    "INSERT INTO `phone_blocklist` (`phone_normalized`,`reason`) "
                    "VALUES (%s,'测试号码拉黑')",
                    (SHARED_PHONE,),
                )
                cur.execute(
                    "UPDATE `customer_contact` SET `block_reason`='DO_NOT_DISTURB' "
                    "WHERE `subject_key`=%s AND `phone`=%s",
                    (SUBJECT_B, SHARED_PHONE),
                )
                cur.execute(
                    "INSERT INTO `customer_contact` "
                    "(`subject_key`,`phone`,`phone_type`,`source_channel`,`block_reason`) "
                    "VALUES (%s,'13900008883','MOBILE','MANUAL','DO_NOT_DISTURB') "
                    "ON DUPLICATE KEY UPDATE `block_reason`=VALUES(`block_reason`)",
                    (SUBJECT_B,),
                )
            conn.commit()
        finally:
            conn.close()

        subject_guard = blocklist.check_guard("13900008882", SUBJECT_A)
        self.assertTrue(subject_guard["blocked"])
        self.assertEqual(subject_guard["level"], "SUBJECT")
        self.assertTrue(subject_guard["subject_blocked"])

        phone_guard = blocklist.check_guard(SHARED_PHONE, None)
        self.assertTrue(phone_guard["blocked"])
        self.assertEqual(phone_guard["level"], "PHONE")
        self.assertTrue(phone_guard["phone_blocked"])

        contact_guard = blocklist.check_guard(SHARED_PHONE, "no-such-subject")
        self.assertTrue(contact_guard["blocked"])
        self.assertEqual(contact_guard["reason"], "BLACKLIST_PHONE")

        clean_guard = blocklist.check_guard("13900008883", SUBJECT_B)
        self.assertTrue(clean_guard["blocked"])
        self.assertEqual(clean_guard["reason"], "DO_NOT_DISTURB")

    def test_job_subject_mapping(self) -> None:
        job_subject_repo.remember("SELFTEST-P3-JOB", "13900008884", SUBJECT_A)
        self.assertEqual(
            job_subject_repo.find_subject_key("SELFTEST-P3-JOB", "13900008884"),
            SUBJECT_A,
        )
        subject_key, status, note = subject_link.resolve(
            {}, "13900008884", "SELFTEST-P3-JOB"
        )
        self.assertEqual(subject_key, SUBJECT_A)
        self.assertEqual(status, subject_link.LINKED)
        self.assertEqual(note, "本地任务映射")


if __name__ == "__main__":
    unittest.main(verbosity=2)
