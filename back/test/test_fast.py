"""fast 套件：纯本地检查，不写数据库、不发消息、不调用外部接口。"""

from __future__ import annotations

import unittest

from test._common import (
    PROJECT_ROOT,
    REPO_ROOT,
    SELFTESTS,
    missing_keys,
    python_exe,
    read_env,
    run_command,
    run_script,
    tail,
)


class CompileTest(unittest.TestCase):
    def test_compileall(self) -> None:
        targets = [
            "app",
            "main.py",
            "run_feishu.py",
            "run_dingtalk.py",
            "run_wecom.py",
            "scripts",
            "test",
        ]
        code, output = run_command(
            [python_exe(), "-m", "compileall", "-q", *targets], timeout=180
        )
        self.assertEqual(code, 0, f"compileall 失败：\n{tail(output)}")


class ExistingSelftestsTest(unittest.TestCase):
    def test_all_existing_selftests(self) -> None:
        failures: list[str] = []
        for script in SELFTESTS:
            with self.subTest(script=script):
                code, output = run_script(f"scripts/{script}", timeout=180)
                if code != 0:
                    failures.append(f"{script}: {tail(output)}")
        self.assertEqual(failures, [], "离线自检失败：\n" + "\n\n".join(failures))


class RequiredFilesTest(unittest.TestCase):
    def test_required_scripts_exist(self) -> None:
        required = [
            "scripts/run_sync.py",
            "scripts/run_analyzer.py",
            "scripts/run_notifier.py",
            "scripts/run_callback.py",
            "scripts/dingtalk_stage1_check.py",
            "scripts/dingtalk_stage3_check.py",
            "scripts/wecom_stage1_check.py",
            "scripts/wecom_stage2_check.py",
            "scripts/wecom_stage3_check.py",
            "scripts/feishu_api_check.py",
            "sql/000_init_db.py",
            "sql/033_create_dingtalk_user.py",
        ]
        missing = [item for item in required if not (PROJECT_ROOT / item).exists()]
        self.assertEqual(missing, [], f"缺少文件：{missing}")


class ConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.env = read_env()
        self.example = read_env(REPO_ROOT / ".env.example")

    def test_critical_keys_present(self) -> None:
        keys = (
            "LLM_API_KEY",
            "LLM_BASE_URL",
            "LLM_MODEL",
            "MYSQL_HOST",
            "MYSQL_PORT",
            "MYSQL_USER",
            "MYSQL_PASSWORD",
            "MYSQL_DATABASE",
            "PG_HOST",
            "PG_PORT",
            "PG_USER",
            "PG_PASSWORD",
            "PG_DATABASE",
            "PG_SCHEMA",
        )
        missing = missing_keys(self.env, keys)
        self.assertEqual(missing, [], f".env 缺少必填项：{missing}")

    def test_channel_value_valid(self) -> None:
        channel = str(self.env.get("CHANNEL", "")).strip().lower()
        self.assertIn(channel, {"feishu", "dingtalk", "wecom"})

    def test_active_channel_credentials_present(self) -> None:
        channel = str(self.env.get("CHANNEL", "")).strip().lower()
        mapping = {
            "feishu": ("FEISHU_APP_ID", "FEISHU_APP_SECRET"),
            "dingtalk": ("DINGTALK_CLIENT_ID", "DINGTALK_CLIENT_SECRET"),
            "wecom": ("WECHAT_BOT_ID", "WECHAT_BOT_SECRET"),
        }
        keys = mapping.get(channel)
        self.assertIsNotNone(keys, f"未知 CHANNEL：{channel}")
        missing = missing_keys(self.env, keys or ())
        self.assertEqual(missing, [], f"当前渠道 {channel} 缺少凭证：{missing}")

    def test_wecom_identity_credentials(self) -> None:
        keys = ("WECHAT_CORP_ID", "WECHAT_AGENT_ID", "WECHAT_AGENT_SECRET")
        missing = missing_keys(self.env, keys)
        if missing:
            self.skipTest(f"企微自建应用凭证未填，身份转换测试 BLOCK：{missing}")

    def test_env_example_has_new_openapi_keys(self) -> None:
        keys = (
            "AICC_OPENAPI_BASE_URL",
            "AICC_OPENAPI_VERSION",
            "AICC_OPENAPI_MAX_CONCURRENCY",
            "AICC_APP_KEY",
            "AICC_APP_SECRET",
        )
        missing = [key for key in keys if key not in self.example]
        self.assertEqual(missing, [], f".env.example 缺少 OpenAPI 配置：{missing}")
