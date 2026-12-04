"""阶段三数据库测试：042 结构/幂等、号码一对多、黑名单隔离、映射冲突。

需要 RUN_DB_TESTS=1，且 MYSQL_DATABASE 必须是测试库（名称含 test）。
"""

from __future__ import annotations

import os
import subprocess
import unittest

import pymysql

from app.core import blocklist
from app.repositories import call_record_repo, contact_repo, job_subject_repo
from app.services import subject_link
from test._common import PROJECT_ROOT, opt_in, python_exe, read_env

SUBJECT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SUBJECT_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
SHARED_PHONE = "13900008881"
MARK_PHONE = "13900008886"
CREDIT_A = "SELFTEST-P3-A"
CREDIT_B = "SELFTEST-P3-B"
JOB_MAIN = "SELFTEST-P3-JOB"
JOB_CONFLICT = "SELFTEST-P3-JOB-CONFLICT"
UNLINKED_RECORD = "SELFTEST-P3-UNLINKED"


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
                    "DELETE FROM `phone_blocklist` WHERE `phone_normalized` IN (%s,%s,%s,%s)",
                    (SHARED_PHONE, MARK_PHONE, "13900008882", "13900008883"),
                ),
                (
                    "DELETE FROM `subject_blocklist` WHERE `subject_key` IN (%s,%s)",
                    (SUBJECT_A, SUBJECT_B),
                ),
                (
                    "DELETE FROM `job_subject_map` WHERE `provider_job_id` IN (%s,%s)",
                    (JOB_MAIN, JOB_CONFLICT),
                ),
                (
                    "DELETE FROM `customer_contact` WHERE `subject_key` IN (%s,%s)",
                    (SUBJECT_A, SUBJECT_B),
                ),
                (
                    "DELETE FROM `customer_profile` WHERE `credit_code` IN (%s,%s)",
                    (CREDIT_A, CREDIT_B),
                ),
                (
                    "DELETE FROM `call_record` WHERE `record_id` = %s",
                    (UNLINKED_RECORD,),
                ),
            ):
                try:
                    cur.execute(sql, params)
                except pymysql.MySQLError:
                    pass
        conn.commit()
    finally:
        conn.close()


def ensure_subjects_and_contacts(phone: str) -> None:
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
                    (key, phone),
                )
        conn.commit()
    finally:
        conn.close()


def ensure_unlinked_call() -> None:
    """幂等造数：一条未关联通话，供 042 重跑保留人工状态用例使用。

    新装测试库只有 LINKED 种子通话；本用例不依赖库内恰好存在未关联行。
    """
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO `call_record` "
                "(`record_id`,`subject_key`,`subject_link_status`,`subject_link_note`,"
                " `subject_link_source`,`customer_phone`,`call_time`,`call_status`) "
                "VALUES (%s,NULL,'UNLINKED','未匹配到主体','MIGRATION',"
                "        '13900008880','2026-12-04 10:00:00','NO_ANSWER') "
                "ON DUPLICATE KEY UPDATE `record_id`=VALUES(`record_id`)",
                (UNLINKED_RECORD,),
            )
        conn.commit()
    finally:
        conn.close()


def run_042() -> tuple[int, str]:
    env = dict(os.environ)
    env["MYSQL_DATABASE"] = str(read_env().get("MYSQL_DATABASE", "")).strip()
    proc = subprocess.run(
        [python_exe(), str(PROJECT_ROOT / "sql" / "042_add_subject_link.py")],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
        check=False,
    )
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()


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
                for name in (
                    "subject_link_status",
                    "subject_link_note",
                    "subject_link_source",
                ):
                    self.assertIn(name, columns)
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

    def test_042_rerun_keeps_manual_status(self) -> None:
        conn = connect()
        original = None
        record_id = ""
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT `record_id`,`subject_link_status`,`subject_link_note`,"
                    "       `subject_link_source` FROM `call_record` "
                    "WHERE `subject_key` IS NULL OR `subject_key`='' "
                    "ORDER BY `id` LIMIT 1"
                )
                row = cur.fetchone()
                if row is None:
                    ensure_unlinked_call()
                    conn.commit()  # 结束当前快照，读取另一连接新提交的造数行
                    cur.execute(
                        "SELECT `record_id`,`subject_link_status`,`subject_link_note`,"
                        "       `subject_link_source` FROM `call_record` "
                        "WHERE `subject_key` IS NULL OR `subject_key`='' "
                        "ORDER BY `id` LIMIT 1"
                    )
                    row = cur.fetchone()
                self.assertIsNotNone(row, "测试库没有未关联通话，请先造数")
                record_id = str(row["record_id"])
                original = (
                    row["subject_link_status"],
                    row["subject_link_note"],
                    row["subject_link_source"],
                )
                cur.execute(
                    "UPDATE `call_record` SET `subject_link_status`='PENDING', "
                    "`subject_link_note`='人工关联测试', `subject_link_source`='MANUAL' "
                    "WHERE `record_id`=%s",
                    (record_id,),
                )
            conn.commit()
        finally:
            conn.close()

        try:
            code, output = run_042()
            self.assertEqual(code, 0, f"042 重复执行失败：\n{output}")
            conn = connect()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT `subject_link_status`,`subject_link_note`,"
                        "       `subject_link_source` FROM `call_record` "
                        "WHERE `record_id`=%s",
                        (record_id,),
                    )
                    row = cur.fetchone()
            finally:
                conn.close()
            self.assertEqual(row["subject_link_status"], "PENDING")
            self.assertEqual(row["subject_link_note"], "人工关联测试")
            self.assertEqual(row["subject_link_source"], "MANUAL")
        finally:
            if original is not None:
                conn = connect()
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE `call_record` SET `subject_link_status`=%s, "
                            "`subject_link_note`=%s, `subject_link_source`=%s "
                            "WHERE `record_id`=%s",
                            (*original, record_id),
                        )
                    conn.commit()
                finally:
                    conn.close()

    def test_phone_one_to_many_pending(self) -> None:
        ensure_subjects_and_contacts(SHARED_PHONE)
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

    def test_contact_block_isolated_by_subject(self) -> None:
        cleanup()
        ensure_subjects_and_contacts(SHARED_PHONE)
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE `customer_contact` SET `block_reason`='DO_NOT_DISTURB' "
                    "WHERE `subject_key`=%s AND `phone`=%s",
                    (SUBJECT_A, SHARED_PHONE),
                )
            conn.commit()
        finally:
            conn.close()

        guard_a = blocklist.check_guard(SHARED_PHONE, SUBJECT_A)
        self.assertTrue(guard_a["blocked"])
        self.assertEqual(guard_a["reason"], "DO_NOT_DISTURB")
        self.assertEqual(guard_a["contact_scope"], "SUBJECT")

        guard_b = blocklist.check_guard(SHARED_PHONE, SUBJECT_B)
        self.assertFalse(guard_b["blocked"], "A 的联系人禁拨不能扩大到 B")

        guard_unknown = blocklist.check_guard(SHARED_PHONE, None)
        self.assertFalse(guard_unknown["blocked"])
        self.assertEqual(guard_unknown["contact_scope"], "UNRESOLVED")

    def test_mark_blocked_scoped(self) -> None:
        cleanup()
        ensure_subjects_and_contacts(MARK_PHONE)
        affected = contact_repo.mark_blocked(MARK_PHONE, "REJECTED", SUBJECT_A)
        self.assertEqual(affected, 1)
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT `subject_key`,`block_reason` FROM `customer_contact` "
                    "WHERE `phone`=%s ORDER BY `subject_key`",
                    (MARK_PHONE,),
                )
                rows = {row["subject_key"]: row["block_reason"] for row in cur.fetchall()}
        finally:
            conn.close()
        self.assertEqual(rows[SUBJECT_A], "REJECTED")
        self.assertIsNone(rows[SUBJECT_B], "A 的禁拨不能写到 B")

        self.assertEqual(
            contact_repo.mark_blocked(MARK_PHONE, "REJECTED", ""),
            0,
            "缺少 subject_key 时必须拒绝回写",
        )

    def test_phone_blocklist_is_global(self) -> None:
        cleanup()
        ensure_subjects_and_contacts(SHARED_PHONE)
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO `phone_blocklist` (`phone_normalized`,`reason`) "
                    "VALUES (%s,'号码级测试')",
                    (SHARED_PHONE,),
                )
            conn.commit()
        finally:
            conn.close()
        for key in (SUBJECT_A, SUBJECT_B, None):
            guard = blocklist.check_guard(SHARED_PHONE, key)
            self.assertTrue(guard["blocked"], f"号码级黑名单应对 {key} 生效")
            self.assertEqual(guard["reason"], "BLACKLIST_PHONE")

    def test_job_subject_mapping_conflict(self) -> None:
        cleanup()
        self.assertEqual(
            job_subject_repo.remember(JOB_MAIN, "13900008884", SUBJECT_A),
            job_subject_repo.MAPPING_CREATED,
        )
        self.assertEqual(
            job_subject_repo.remember(JOB_MAIN, "13900008884", SUBJECT_A),
            job_subject_repo.MAPPING_EXISTING,
        )
        with self.assertRaises(job_subject_repo.JobSubjectConflict):
            job_subject_repo.remember(JOB_MAIN, "13900008884", SUBJECT_B)
        self.assertEqual(
            job_subject_repo.find_subject_key(JOB_MAIN, "13900008884"),
            SUBJECT_A,
            "冲突后必须保留原映射",
        )
        subject_key, status, note = subject_link.resolve(
            {}, "13900008884", JOB_MAIN
        )
        self.assertEqual(subject_key, SUBJECT_A)
        self.assertEqual(status, subject_link.LINKED)
        self.assertEqual(note, "本地任务映射")


if __name__ == "__main__":
    unittest.main(verbosity=2)
