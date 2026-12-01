"""channels 套件：三渠道真机冒烟。默认跳过，需 RUN_CHANNEL_TESTS=1。

通过环境变量提供接收人：
- TEST_DINGTALK_USER_ID
- TEST_FEISHU_OPEN_ID
- TEST_WECOM_USERID

会真实创建任务的用例还需 RUN_DINGTALK_CREATE_FLOW=1；启动流程默认 dry-run。
"""

from __future__ import annotations

import os
import unittest

from test._common import missing_keys, opt_in, read_env, run_script, tail


def env_value(name: str) -> str:
    return str(os.getenv(name, "")).strip()


@unittest.skipUnless(opt_in("RUN_CHANNEL_TESTS"), "需 RUN_CHANNEL_TESTS=1 显式开启")
class DingtalkChannelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.user_id = env_value("TEST_DINGTALK_USER_ID")

    def test_config_and_token(self) -> None:
        for command in ("check", "token"):
            with self.subTest(command=command):
                code, output = run_script("scripts/dingtalk_stage1_check.py", command, timeout=120)
                self.assertEqual(code, 0, f"dingtalk {command} 失败：\n{tail(output)}")

    def test_push(self) -> None:
        if not self.user_id:
            self.skipTest("未设置 TEST_DINGTALK_USER_ID")
        code, output = run_script(
            "scripts/dingtalk_stage1_check.py", "push", "--user-id", self.user_id, timeout=120
        )
        self.assertEqual(code, 0, f"钉钉推送失败：\n{tail(output)}")

    def test_union_id(self) -> None:
        if not self.user_id:
            self.skipTest("未设置 TEST_DINGTALK_USER_ID")
        code, output = run_script(
            "scripts/dingtalk_stage3_check.py", "union-id", "--user-id", self.user_id, timeout=120
        )
        self.assertEqual(code, 0, f"钉钉 unionId 查询失败：\n{tail(output)}")

    def test_startflow_dryrun(self) -> None:
        if not self.user_id:
            self.skipTest("未设置 TEST_DINGTALK_USER_ID")
        code, output = run_script(
            "scripts/dingtalk_stage1_check.py",
            "startflow",
            "--user-id",
            self.user_id,
            "--seconds",
            "300",
            timeout=360,
        )
        self.assertEqual(code, 0, f"钉钉启动流程 dry-run 失败：\n{tail(output)}")

    def test_statusflow(self) -> None:
        if not self.user_id:
            self.skipTest("未设置 TEST_DINGTALK_USER_ID")
        args = [
            "scripts/dingtalk_stage1_check.py",
            "statusflow",
            "--user-id",
            self.user_id,
            "--seconds",
            "240",
        ]
        keyword = env_value("TEST_TASK_KEYWORD")
        if keyword:
            args.extend(["--keyword", keyword])
        code, output = run_script(*args, timeout=300)
        self.assertEqual(code, 0, f"钉钉状态流程失败：\n{tail(output)}")

    def test_createflow(self) -> None:
        if not self.user_id:
            self.skipTest("未设置 TEST_DINGTALK_USER_ID")
        if not opt_in("RUN_DINGTALK_CREATE_FLOW"):
            self.skipTest("未设置 RUN_DINGTALK_CREATE_FLOW=1，避免真实创建外呼任务")
        code, output = run_script(
            "scripts/dingtalk_stage1_check.py",
            "createflow",
            "--user-id",
            self.user_id,
            "--seconds",
            "300",
            timeout=360,
        )
        self.assertEqual(code, 0, f"钉钉创建流程失败：\n{tail(output)}")


@unittest.skipUnless(opt_in("RUN_CHANNEL_TESTS"), "需 RUN_CHANNEL_TESTS=1 显式开启")
class FeishuChannelTest(unittest.TestCase):
    def test_api_check(self) -> None:
        open_id = env_value("TEST_FEISHU_OPEN_ID")
        if not open_id:
            self.skipTest("未设置 TEST_FEISHU_OPEN_ID")
        code, output = run_script(
            "scripts/feishu_api_check.py", "--open-id", open_id, "--only", "all", timeout=180
        )
        self.assertEqual(code, 0, f"飞书接口检查失败：\n{tail(output)}")


@unittest.skipUnless(opt_in("RUN_CHANNEL_TESTS"), "需 RUN_CHANNEL_TESTS=1 显式开启")
class WecomChannelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.user_id = env_value("TEST_WECOM_USERID")
        self.env = read_env()

    def test_stage1(self) -> None:
        if not self.user_id:
            self.skipTest("未设置 TEST_WECOM_USERID")
        code, output = run_script(
            "scripts/wecom_stage1_check.py",
            "--userid",
            self.user_id,
            "--timeout",
            "120",
            timeout=180,
        )
        self.assertEqual(code, 0, f"企微阶段 1 冒烟失败：\n{tail(output)}")

    def test_stage2_card(self) -> None:
        if not self.user_id:
            self.skipTest("未设置 TEST_WECOM_USERID")
        code, output = run_script(
            "scripts/wecom_stage2_check.py",
            "--userid",
            self.user_id,
            "--listen",
            "--timeout",
            "120",
            timeout=180,
        )
        self.assertEqual(code, 0, f"企微阶段 2 发卡失败：\n{tail(output)}")

    def test_stage3_identity(self) -> None:
        missing = missing_keys(
            self.env, ("WECHAT_CORP_ID", "WECHAT_AGENT_ID", "WECHAT_AGENT_SECRET")
        )
        if missing:
            self.skipTest(f"企微自建应用凭证未填，阶段 3 BLOCK：{missing}")
        code, output = run_script("scripts/wecom_stage3_check.py", "--token-only", timeout=120)
        self.assertEqual(code, 0, f"企微 access_token 获取失败：\n{tail(output)}")
