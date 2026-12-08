"""job_subject_map 同任务同号码映射冲突测试（单元）。"""

from __future__ import annotations

import unittest
from unittest import mock

from app.repositories import job_subject_repo

JOB = "JOB-P3-CONFLICT"
PHONE = "13800001234"
KEY_A = "11111111-1111-4111-8111-111111111111"
KEY_B = "22222222-2222-4222-8222-222222222222"


class FakeCursor:
    def __init__(self, existing: str, inserted: bool) -> None:
        self.existing = existing
        self.inserted = inserted
        self.rowcount = 0
        self._row = None

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        return None

    def execute(self, sql: str, params: tuple = ()) -> None:
        if sql.strip().startswith("INSERT"):
            self.rowcount = 1 if self.inserted else 0
        elif "SELECT" in sql:
            self._row = {"subject_key": self.existing}

    def fetchone(self):
        return self._row


class FakeConn:
    def __init__(self, existing: str, inserted: bool) -> None:
        self._cursor = FakeCursor(existing, inserted)
        self.committed = False

    def cursor(self):
        return self._cursor

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        return None

    def close(self) -> None:
        return None


class JobSubjectMapTest(unittest.TestCase):
    def test_same_subject_is_idempotent(self) -> None:
        fake = FakeConn(KEY_A, inserted=False)
        with mock.patch.object(job_subject_repo, "connect", return_value=fake):
            result = job_subject_repo.remember(JOB, PHONE, KEY_A)
        self.assertEqual(result, job_subject_repo.MAPPING_EXISTING)
        self.assertTrue(fake.committed)

    def test_new_mapping_created(self) -> None:
        fake = FakeConn(KEY_A, inserted=True)
        with mock.patch.object(job_subject_repo, "connect", return_value=fake):
            result = job_subject_repo.remember(JOB, PHONE, KEY_A)
        self.assertEqual(result, job_subject_repo.MAPPING_CREATED)

    def test_different_subject_conflicts(self) -> None:
        fake = FakeConn(KEY_A, inserted=False)
        with mock.patch.object(job_subject_repo, "connect", return_value=fake):
            with self.assertRaises(job_subject_repo.JobSubjectConflict) as ctx:
                job_subject_repo.remember(JOB, PHONE, KEY_B)
        self.assertEqual(ctx.exception.existing_subject_key, KEY_A)
        self.assertEqual(ctx.exception.incoming_subject_key, KEY_B)

    def test_empty_fields_rejected(self) -> None:
        with self.assertRaises(ValueError):
            job_subject_repo.remember("", PHONE, KEY_A)


if __name__ == "__main__":
    unittest.main(verbosity=2)
