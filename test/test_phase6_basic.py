"""阶段六：BASIC 最小模板测试（号码规则、导入去重、主体键复用、统计回写）。"""

from __future__ import annotations

import unittest

import pymysql

from app.profiles.base import SubjectDraft, SubjectStats
from app.profiles.basic.repository import display_name, normalize_phone
from app.profiles.registry import get_adapter
from app.services import subject_link
from test._common import opt_in, read_env

PHONE_A = "13900007701"
PHONE_B = "13900007702"
PHONE_C = "13900007703"
INVALID_PHONE = "12345"
RECORD_1 = "SELFTEST-P6-R1"
RECORD_2 = "SELFTEST-P6-R2"
ALL_PHONES = (PHONE_A, PHONE_B, PHONE_C)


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
            placeholders = ",".join(["%s"] * len(ALL_PHONES))
            cur.execute(
                f"SELECT DISTINCT `subject_key` FROM `customer_contact` "
                f"WHERE `phone` IN ({placeholders})",
                ALL_PHONES,
            )
            keys = [str(row["subject_key"]) for row in cur.fetchall()]
            cur.execute(
                "DELETE FROM `call_record` WHERE `record_id` IN (%s,%s)",
                (RECORD_1, RECORD_2),
            )
            cur.execute(
                f"DELETE FROM `customer_contact` WHERE `phone` IN ({placeholders})",
                ALL_PHONES,
            )
            if keys:
                key_placeholders = ",".join(["%s"] * len(keys))
                cur.execute(
                    f"DELETE FROM `basic_profile` WHERE `subject_key` IN ({key_placeholders})",
                    tuple(keys),
                )
        conn.commit()
    finally:
        conn.close()


def draft(name: str, phone: str, contact_name: str = "") -> SubjectDraft:
    return SubjectDraft(
        subject_type="BASIC",
        subject_name=name,
        fields={"phone": phone, "contact_name": contact_name},
    )


class PhoneRulesTest(unittest.TestCase):
    def test_normalize_phone(self) -> None:
        self.assertEqual(normalize_phone("139 0000 7701"), PHONE_A)
        self.assertEqual(normalize_phone("+86-139-0000-7701"), PHONE_A)
        self.assertEqual(normalize_phone("１３９００００７７０１"), PHONE_A)
        self.assertEqual(normalize_phone("88880001"), "88880001")
        self.assertIsNone(normalize_phone("12345"))
        self.assertIsNone(normalize_phone(""))
        self.assertIsNone(normalize_phone("1390000770a"))

    def test_display_name_fallback(self) -> None:
        self.assertEqual(display_name("张三", PHONE_A), "张三")
        self.assertEqual(display_name("", PHONE_A), "7701")
        self.assertEqual(display_name("", None), "未命名主体")


@unittest.skipUnless(opt_in("RUN_DB_TESTS"), "需 RUN_DB_TESTS=1 显式开启")
class BasicProfileDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        database = str(read_env().get("MYSQL_DATABASE", "")).lower()
        if "test" not in database:
            raise unittest.SkipTest("MYSQL_DATABASE 不是测试库，拒绝执行 BASIC db 测试")

    def setUp(self) -> None:
        cleanup()
        self.adapter = get_adapter("BASIC")

    def tearDown(self) -> None:
        cleanup()

    def test_import_dedupe_and_invalid(self) -> None:
        result = self.adapter.import_subjects(
            [
                draft("张三", "139 0000 7701", "张三"),
                draft("", "+86-139-0000-7701", "张三"),
                draft("", INVALID_PHONE),
            ]
        )
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["duplicated_count"], 1)
        self.assertEqual(result["invalid_count"], 1)
        self.assertEqual(result["conflict_count"], 0)
        self.assertEqual(result["contacts"], 1)
        self.assertEqual(result["errors"][0]["reason"], "INVALID_PHONE")

        rows = self.adapter.search_subjects("张三")
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(rows[0]["contacts"]), 1)
        self.assertEqual(rows[0]["contacts"][0]["phone"], PHONE_A)

    def test_reimport_reuses_subject_key(self) -> None:
        self.adapter.import_subjects([draft("张三", PHONE_A, "张三")])
        before = self.adapter.search_subjects(PHONE_A)[0]
        key = before["subject_key"]

        result = self.adapter.import_subjects([draft("张三改", PHONE_A, "张三改")])
        self.assertEqual(result["created"], 0)
        self.assertEqual(result["updated"], 1)

        after = self.adapter.search_subjects("张三改")[0]
        self.assertEqual(after["subject_key"], key)
        self.assertEqual(after["subject_name"], "张三改")

    def test_same_name_different_phone_creates_two_subjects(self) -> None:
        result = self.adapter.import_subjects(
            [draft("李四", PHONE_A), draft("李四", PHONE_B)]
        )
        self.assertEqual(result["created"], 2)
        rows = self.adapter.search_subjects("李四")
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({row["subject_key"] for row in rows}), 2)

    def test_create_reuses_existing_phone(self) -> None:
        first = self.adapter.create_subject(draft("王五", PHONE_A))
        second = self.adapter.create_subject(draft("王五改", PHONE_A))
        self.assertEqual(first.subject_key, second.subject_key)
        profile = self.adapter.get_subject(first.subject_key)
        self.assertEqual(profile["subject_name"], "王五改")

    def test_update_subject_whitelist(self) -> None:
        subject = self.adapter.create_subject(draft("赵六", PHONE_A))
        self.assertTrue(
            self.adapter.update_subject(
                subject.subject_key, {"subject_name": "赵六改", "unknown": "x"}
            )
        )
        self.assertEqual(
            self.adapter.get_subject_name(subject.subject_key), "赵六改"
        )
        self.assertFalse(
            self.adapter.update_subject(subject.subject_key, {"unknown": "x"})
        )

    def test_refresh_aggregates_from_call_record(self) -> None:
        subject = self.adapter.create_subject(draft("钱七", PHONE_C))
        conn = connect()
        try:
            with conn.cursor() as cur:
                for record_id, call_time in (
                    (RECORD_1, "2026-12-01 10:00:00"),
                    (RECORD_2, "2026-12-03 11:00:00"),
                ):
                    cur.execute(
                        "INSERT INTO `call_record` "
                        "(`record_id`,`subject_key`,`subject_link_status`,"
                        " `customer_phone`,`call_time`,`call_status`) "
                        "VALUES (%s,%s,'LINKED',%s,%s,'ANSWERED')",
                        (record_id, subject.subject_key, PHONE_C, call_time),
                    )
            conn.commit()
        finally:
            conn.close()

        self.adapter.refresh_aggregates(subject.subject_key)
        profile = self.adapter.get_subject(subject.subject_key)
        self.assertEqual(profile["call_times"], 2)
        self.assertEqual(
            profile["last_call_at"].strftime("%Y-%m-%d %H:%M"),
            "2026-12-03 11:00",
        )

        self.adapter.refresh_aggregates(
            subject.subject_key, SubjectStats(call_times=9, last_call_at=None)
        )
        self.assertEqual(
            self.adapter.get_subject(subject.subject_key)["call_times"], 9
        )

    def test_search_by_phone_and_contact_name(self) -> None:
        self.adapter.import_subjects([draft("孙八", PHONE_B, "孙经理")])
        by_phone = self.adapter.search_subjects(PHONE_B)
        by_contact = self.adapter.search_subjects("孙经理")
        self.assertEqual(len(by_phone), 1)
        self.assertEqual(len(by_contact), 1)
        self.assertEqual(by_phone[0]["subject_key"], by_contact[0]["subject_key"])
        self.assertEqual(by_phone[0]["match_type"], "phone")
        self.assertEqual(by_contact[0]["match_type"], "contact_name")

    def test_unique_phone_links_subject(self) -> None:
        self.adapter.import_subjects([draft("周九", PHONE_A)])
        key, status, note = subject_link.resolve({}, PHONE_A)
        self.assertEqual(status, subject_link.LINKED)
        self.assertEqual(note, "号码唯一匹配")
        self.assertEqual(key, self.adapter.search_subjects("周九")[0]["subject_key"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
