"""integration 套件：单轮业务链路。默认跳过，需 RUN_INTEGRATION_TESTS=1。

注意：
1. run_sync / run_analyzer 会写测试库，必要时调用大模型；
2. run_notifier 会真实发消息，必须再设置 ALLOW_REAL_NOTIFY=1 才执行；
3. 执行前确认 .env 指向测试库、测试渠道与测试接收人。
"""

from __future__ import annotations

import os
import unittest

from test._common import opt_in, run_script, tail
from test.test_db import TEST_RECORD_ID, connect, seed_call_and_brief

VALID_LEVELS = {"HIGH", "MEDIUM", "LOW", "INVALID"}


@unittest.skipUnless(opt_in("RUN_INTEGRATION_TESTS"), "需 RUN_INTEGRATION_TESTS=1 显式开启")
class PipelineOnceTest(unittest.TestCase):
    def test_sync_once(self) -> None:
        code, output = run_script("scripts/run_sync.py", "--once", "--days", "7", timeout=300)
        self.assertEqual(code, 0, f"run_sync 失败：\n{tail(output)}")

    def test_analyzer_once(self) -> None:
        seed_call_and_brief()
        code, output = run_script(
            "scripts/run_analyzer.py", "--once", "--batch", "5", timeout=300
        )
        self.assertEqual(code, 0, f"run_analyzer 失败：\n{tail(output)}")

        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT intent_level FROM agent_analysis WHERE record_id=%s ORDER BY id DESC LIMIT 1",
                    (TEST_RECORD_ID,),
                )
                row = cur.fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(row, "测试通话未生成 agent_analysis")
        self.assertIn(str(row[0]).upper(), VALID_LEVELS)

    @unittest.skipUnless(opt_in("ALLOW_REAL_NOTIFY"), "需 ALLOW_REAL_NOTIFY=1 才会真实发消息")
    def test_notifier_once(self) -> None:
        code, output = run_script("scripts/run_notifier.py", "--once", timeout=180)
        self.assertEqual(code, 0, f"run_notifier 失败：\n{tail(output)}")

    def test_public_callback_readonly(self) -> None:
        base = str(os.getenv("CALLBACK_BASE_URL", "")).strip()
        if not base:
            self.skipTest("未设置 CALLBACK_BASE_URL；公网回调检查跳过")
        code, output = run_script("scripts/live_check_callback.py", "--base", base, timeout=120)
        self.assertEqual(code, 0, f"公网回调连通性失败：\n{tail(output)}")
