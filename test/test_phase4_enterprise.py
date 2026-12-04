"""阶段四：企业适配器完整性回归（开发计划 v3 §7.2 十项检查）。

覆盖：
    01 企业档案 CRUD（适配器 create/get/update/search，UUID v4）
    02 适配器导入复用 subject_key（重复导入不新建主体）
    03 联系人一号多主体（uk_subject_phone，反查返回全部主体）
    04 企业主体 ID 映射（种子数据 UUID 化、双键保留、无重复）
    05 企业黑名单（主体级/号码级独立，不互相扩大）
    06 通话统计回写（adapter.refresh_aggregates → customer_profile）
    07 企业分析上下文（analyze_context 返回行业字段）
    08 通话记录查询（按 subject_key 查历史、三态分类）
    09 企查查 Excel 导入（012 脚本：一对多、重复导入复用 UUID）
    10 派单/通知主体名称一致性（dispatch_notice 与适配器同名）

需要 RUN_DB_TESTS=1，且 MYSQL_DATABASE 必须是测试库（名称含 test）。
造数统一 SELFTEST-P4 前缀，setUp/tearDown 清理，可重复执行。
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
import uuid
from datetime import datetime
from pathlib import Path

import pymysql

from app.core import blocklist
from app.profiles.base import SubjectDraft
from app.repositories import call_record_repo
from app.services import profile_service
from test._common import PROJECT_ROOT, opt_in, python_exe, read_env

CREDIT_A = "SELFTEST-P4-A"
CREDIT_B = "SELFTEST-P4-B"
CREDIT_CRUD = "SELFTEST-P4-CRUD"
CREDIT_IMP_A = "SELFTEST-P4-IMP-A"
CREDIT_IMP_B = "SELFTEST-P4-IMP-B"
ALL_CREDITS = (CREDIT_A, CREDIT_B, CREDIT_CRUD, CREDIT_IMP_A, CREDIT_IMP_B)

PHONE_A = "13900007771"
PHONE_SHARED = "13900007779"
PHONE_IMP_SHARED = "13900007780"
PHONE_IMP_B = "13900007781"

RECORD_1 = "SELFTEST-P4-R1"
RECORD_2 = "SELFTEST-P4-R2"
IMPORT_FILE_NAME = "selftest_p4_qichacha.xlsx"

SEED_SUBJECT_A = "11111111-1111-4111-8111-111111111111"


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


def fetch_all(sql: str, params: tuple = ()) -> list[dict]:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params or None)
            return list(cur.fetchall())
    finally:
        conn.close()


def subject_key_by_credit(credit_code: str) -> str | None:
    rows = fetch_all(
        "SELECT subject_key FROM customer_profile WHERE credit_code=%s", (credit_code,)
    )
    return str(rows[0]["subject_key"]) if rows else None


def cleanup() -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            for sql, params in (
                ("DELETE FROM call_record WHERE record_id IN (%s,%s)", (RECORD_1, RECORD_2)),
                (
                    "DELETE FROM subject_blocklist WHERE subject_key IN "
                    "(SELECT subject_key FROM customer_profile WHERE credit_code IN (%s,%s))",
                    (CREDIT_A, CREDIT_B),
                ),
                (
                    "DELETE FROM phone_blocklist WHERE phone_normalized IN (%s,%s,%s)",
                    (PHONE_A, PHONE_SHARED, PHONE_IMP_SHARED),
                ),
                (
                    "DELETE FROM customer_contact WHERE subject_key IN "
                    "(SELECT subject_key FROM customer_profile WHERE credit_code IN (%s,%s,%s,%s,%s))",
                    ALL_CREDITS,
                ),
                (
                    "DELETE FROM customer_profile WHERE credit_code IN (%s,%s,%s,%s,%s)",
                    ALL_CREDITS,
                ),
                ("DELETE FROM import_batch WHERE file_name=%s", (IMPORT_FILE_NAME,)),
            ):
                try:
                    cur.execute(sql, params)
                except pymysql.MySQLError:
                    pass
        conn.commit()
    finally:
        conn.close()


def ensure_subjects() -> tuple[str, str]:
    """通过公共适配器入口幂等造数两家企业，返回 subject_key。"""
    profile_service.import_subjects(
        [
            SubjectDraft(
                subject_type="ENTERPRISE",
                subject_name="阶段四测试企业甲",
                external_id=CREDIT_A,
                fields={"industry": "软件测试业", "contacts": [
                    {"phone": PHONE_A, "is_primary": True},
                    {"phone": PHONE_SHARED},
                ]},
            ),
            SubjectDraft(
                subject_type="ENTERPRISE",
                subject_name="阶段四测试企业乙",
                external_id=CREDIT_B,
                fields={"contacts": [{"phone": PHONE_SHARED, "is_primary": True}]},
            ),
        ]
    )
    key_a = subject_key_by_credit(CREDIT_A)
    key_b = subject_key_by_credit(CREDIT_B)
    assert key_a and key_b, "造数失败：未取得 subject_key"
    return key_a, key_b


def ensure_calls(subject_key: str) -> None:
    for record_id, call_time in (
        (RECORD_1, datetime(2026, 12, 4, 10, 0, 0)),
        (RECORD_2, datetime(2026, 12, 4, 11, 30, 0)),
    ):
        call_record_repo.upsert_call_record(
            {
                "record_id": record_id,
                "subject_key": subject_key,
                "subject_link_status": "LINKED",
                "subject_link_source": "SYSTEM",
                "customer_phone": PHONE_A,
                "call_time": call_time,
                "duration": 60,
                "call_status": "ANSWERED",
            }
        )


def run_012(xlsx_path: Path) -> tuple[int, str]:
    env = dict(os.environ)
    env["MYSQL_DATABASE"] = str(read_env().get("MYSQL_DATABASE", "")).strip()
    proc = subprocess.run(
        [python_exe(), str(PROJECT_ROOT / "sql" / "012_import_qichacha.py"),
         str(xlsx_path), "--operator", "SELFTEST-P4"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        env=env,
        check=False,
    )
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()


def build_import_xlsx(path: Path) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["统一社会信用代码", "企业名称", "有效手机号", "更多电话", "法定代表人", "所属行业"])
    ws.append([CREDIT_IMP_A, "阶段四导入企业甲", PHONE_IMP_SHARED, "", "测试法人甲", "导入测试业"])
    ws.append([CREDIT_IMP_B, "阶段四导入企业乙", PHONE_IMP_SHARED, PHONE_IMP_B, "测试法人乙", "导入测试业"])
    wb.save(path)


@unittest.skipUnless(opt_in("RUN_DB_TESTS"), "需 RUN_DB_TESTS=1 显式开启")
class Phase4EnterpriseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        database = str(read_env().get("MYSQL_DATABASE", "")).lower()
        if "test" not in database:
            raise unittest.SkipTest("MYSQL_DATABASE 不是测试库，拒绝执行阶段四 db 测试")
        cleanup()

    @classmethod
    def tearDownClass(cls) -> None:
        cleanup()

    def test_01_adapter_crud_uuid(self) -> None:
        subject = profile_service.create_subject(
            SubjectDraft(
                subject_type="ENTERPRISE",
                subject_name="阶段四CRUD企业",
                external_id=CREDIT_CRUD,
                fields={"industry": "CRUD测试业"},
            )
        )
        key = subject.subject_key
        self.assertEqual(uuid.UUID(key).version, 4, "subject_key 必须是 UUID v4")
        self.assertEqual(subject.subject_type, "ENTERPRISE")

        profile = profile_service.get_profile(key)
        self.assertIsNotNone(profile)
        self.assertEqual(profile["company_name"], "阶段四CRUD企业")
        self.assertEqual(profile["credit_code"], CREDIT_CRUD)

        self.assertTrue(profile_service.update_subject(key, {"note": "阶段四更新验证"}))
        self.assertEqual(profile_service.get_profile(key)["note"], "阶段四更新验证")
        # 非白名单字段不得写入
        self.assertFalse(profile_service.update_subject(key, {"credit_code": "HACK"}))
        self.assertEqual(profile_service.get_profile(key)["credit_code"], CREDIT_CRUD)

        rows = profile_service.search_subjects("阶段四CRUD企业")
        self.assertIn(key, [str(r["subject_key"]) for r in rows])
        self.assertEqual(profile_service.get_subject_name(key), "阶段四CRUD企业")

    def test_02_import_reuse_subject_key(self) -> None:
        key_a, _ = ensure_subjects()
        result = profile_service.import_subjects(
            [SubjectDraft(
                subject_type="ENTERPRISE",
                subject_name="阶段四测试企业甲改名",
                external_id=CREDIT_A,
                fields={},
            )]
        )
        self.assertEqual(result["updated"], 1)
        self.assertEqual(result["created"], 0)
        self.assertEqual(subject_key_by_credit(CREDIT_A), key_a, "重复导入不得更换 subject_key")
        self.assertEqual(profile_service.get_subject_name(key_a), "阶段四测试企业甲改名")

    def test_03_contact_one_to_many(self) -> None:
        key_a, key_b = ensure_subjects()
        keys = call_record_repo.find_subject_keys_by_phone(PHONE_SHARED)
        self.assertEqual(sorted(keys), sorted([key_a, key_b]))
        self.assertIsNone(
            call_record_repo.find_subject_key_by_phone(PHONE_SHARED),
            "多主体号码禁止返回单一主体",
        )
        rows = fetch_all(
            "SELECT subject_key FROM customer_contact WHERE phone=%s", (PHONE_SHARED,)
        )
        self.assertEqual(len(rows), 2, "同一号码应保留两条主体关系")

    def test_04_seed_subject_id_mapping(self) -> None:
        rows = fetch_all(
            "SELECT subject_key, credit_code FROM customer_profile "
            "WHERE credit_code NOT LIKE 'SELFTEST-%'"
        )
        self.assertTrue(rows, "测试库缺少种子企业")
        seen: set[str] = set()
        for row in rows:
            key = str(row["subject_key"])
            self.assertEqual(uuid.UUID(key).version, 4, f"{row['credit_code']} 主体键非 UUID v4")
            self.assertNotIn(key, seen, "subject_key 重复")
            seen.add(key)
            self.assertTrue(str(row["credit_code"]).strip(), "credit_code 外部标识必须保留")

    def test_05_blacklist_independent(self) -> None:
        key_a, key_b = ensure_subjects()
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO subject_blocklist (subject_key, reason, source) "
                    "VALUES (%s,'阶段四主体拉黑','MANUAL')",
                    (key_a,),
                )
            conn.commit()
        finally:
            conn.close()

        guard_a = blocklist.check_guard(PHONE_A, key_a)
        self.assertEqual(guard_a["check_status"], "OK")
        self.assertTrue(guard_a["blocked"])
        self.assertEqual(guard_a["level"], "SUBJECT")
        self.assertFalse(guard_a["phone_blocked"], "主体拉黑不得扩大为号码拉黑")

        guard_b = blocklist.check_guard(PHONE_SHARED, key_b)
        self.assertFalse(guard_b["blocked"], "主体拉黑不得波及共享号码的其他主体")

        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO phone_blocklist (phone_normalized, reason, source) "
                    "VALUES (%s,'阶段四号码拉黑','MANUAL')",
                    (PHONE_SHARED,),
                )
            conn.commit()
        finally:
            conn.close()

        guard_shared = blocklist.check_guard(PHONE_SHARED, key_b)
        self.assertTrue(guard_shared["blocked"])
        self.assertEqual(guard_shared["level"], "PHONE")
        self.assertFalse(guard_shared["subject_blocked"], "号码拉黑不得扩大为主体拉黑")
        guard_other = blocklist.check_guard(PHONE_A, key_a)
        self.assertEqual(guard_other["level"], "SUBJECT", "其他号码不受号码拉黑影响")

    def test_06_refresh_aggregates(self) -> None:
        key_a, _ = ensure_subjects()
        ensure_calls(key_a)
        profile_service.refresh_aggregates(key_a)
        profile = profile_service.get_profile(key_a)
        self.assertEqual(int(profile["call_times"]), 2)
        self.assertEqual(
            str(profile["last_call_at"]), "2026-12-04 11:30:00"
        )

    def test_07_analyze_context(self) -> None:
        key_a, _ = ensure_subjects()
        context = profile_service.analyze_context(key_a)
        self.assertEqual(context["credit_code"], CREDIT_A)
        self.assertEqual(context["industry"], "软件测试业")
        self.assertIn("contacts", context)

    def test_08_call_history_and_status(self) -> None:
        key_a, _ = ensure_subjects()
        ensure_calls(key_a)
        history = call_record_repo.list_subject_history(key_a, exclude_record_id=RECORD_2)
        self.assertIn(RECORD_1, [r["record_id"] for r in history])
        record = call_record_repo.get_call_record(RECORD_1)
        self.assertEqual(record["subject_key"], key_a)
        self.assertEqual(record["subject_link_status"], "LINKED")
        self.assertEqual(call_record_repo.count_call_records(RECORD_1), 1, "重复回调不得新增行")

    def test_09_qichacha_excel_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / IMPORT_FILE_NAME
            build_import_xlsx(xlsx)
            code, output = run_012(xlsx)
            self.assertEqual(code, 0, f"012 导入失败：\n{output}")

            key_a = subject_key_by_credit(CREDIT_IMP_A)
            key_b = subject_key_by_credit(CREDIT_IMP_B)
            self.assertIsNotNone(key_a)
            self.assertIsNotNone(key_b)
            self.assertEqual(uuid.UUID(key_a).version, 4)
            self.assertEqual(uuid.UUID(key_b).version, 4)

            owners = fetch_all(
                "SELECT subject_key FROM customer_contact WHERE phone=%s",
                (PHONE_IMP_SHARED,),
            )
            self.assertEqual(
                sorted(str(r["subject_key"]) for r in owners),
                sorted([key_a, key_b]),
                "跨主体重复号码必须各自保留关系，不得丢弃",
            )

            code, output = run_012(xlsx)
            self.assertEqual(code, 0, f"012 重复导入失败：\n{output}")
            self.assertEqual(subject_key_by_credit(CREDIT_IMP_A), key_a, "重复导入必须复用 UUID")
            self.assertEqual(subject_key_by_credit(CREDIT_IMP_B), key_b)
            count = fetch_all(
                "SELECT COUNT(*) AS c FROM customer_profile WHERE credit_code IN (%s,%s)",
                (CREDIT_IMP_A, CREDIT_IMP_B),
            )[0]["c"]
            self.assertEqual(int(count), 2, "重复导入不得新建主体")

    def test_10_dispatch_name_consistency(self) -> None:
        rows = fetch_all(
            "SELECT subject_key, subject_name FROM dispatch_notice "
            "WHERE subject_key=%s LIMIT 1",
            (SEED_SUBJECT_A,),
        )
        if not rows:
            self.skipTest("测试库无种子派单记录")
        name = profile_service.get_subject_name(str(rows[0]["subject_key"]))
        self.assertEqual(rows[0]["subject_name"], name, "派单主体名称必须与适配器一致")


if __name__ == "__main__":
    unittest.main(verbosity=2)