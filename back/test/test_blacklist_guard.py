"""黑名单查询异常必须阻断派单，且通话记录仍要入库。"""

from __future__ import annotations

import unittest
from unittest import mock

import pymysql

from app.core import blocklist
from app.services import ingest, intent


class BlocklistErrorTest(unittest.TestCase):
    def test_query_error_is_explicit(self) -> None:
        with mock.patch.object(
            blocklist,
            "connect",
            side_effect=pymysql.OperationalError(2003, "db down"),
        ):
            guard = blocklist.check_guard("13800000000", "11111111-1111-4111-8111-111111111111")
        self.assertEqual(guard["check_status"], blocklist.CHECK_ERROR)
        self.assertFalse(guard["blocked"], "查询异常不能伪造成黑名单命中")
        self.assertIn("db down", guard["error"] or "")

    def test_intent_returns_error_code(self) -> None:
        guard = {
            "check_status": blocklist.CHECK_ERROR,
            "blocked": False,
            "error": "db down",
        }
        self.assertEqual(
            intent.check_block({"call_status": "ANSWERED"}, guard),
            "BLACKLIST_CHECK_ERROR",
        )

    def test_ingest_saves_but_skips_notify_and_analysis(self) -> None:
        error_guard = {
            "check_status": blocklist.CHECK_ERROR,
            "blocked": False,
            "error": "db down",
        }
        record = {
            "record_id": "SELFTEST-BLOCKLIST-ERROR",
            "subject_key": "11111111-1111-4111-8111-111111111111",
            "subject_link_status": "LINKED",
            "customer_phone": "13800000000",
            "call_status": "ANSWERED",
            "asr_transcript": "[客户] 想了解一下",
        }

        fake_conn = mock.MagicMock()
        with mock.patch.object(ingest.blocklist, "check_guard", return_value=error_guard), \
             mock.patch.object(ingest, "connect", return_value=fake_conn), \
             mock.patch.object(ingest.call_record_repo, "upsert_call_record") as upsert, \
             mock.patch.object(ingest.dispatch_repo, "get_notice_by_record") as get_notice, \
             mock.patch.object(ingest.dispatch_repo, "next_assignee") as next_assignee, \
             mock.patch.object(ingest.dispatch_repo, "enqueue_notice") as enqueue, \
             mock.patch.object(ingest.lead_brief_repo, "enqueue") as lead_enqueue:
            result = ingest.persist_record(record)

        self.assertTrue(result["saved"])
        self.assertIsNone(result["notice_id"])
        upsert.assert_called_once()
        get_notice.assert_not_called()
        next_assignee.assert_not_called()
        enqueue.assert_not_called()
        lead_enqueue.assert_not_called()
        fake_conn.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
