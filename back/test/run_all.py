"""统一测试入口。

用法（在项目根目录执行）：
    .venv/Scripts/python.exe -m test.run_all --suite fast
    .venv/Scripts/python.exe -m test.run_all --suite all

默认只跑 fast。db / integration / channels 需要对应环境变量显式开启：
    RUN_DB_TESTS=1
    RUN_INTEGRATION_TESTS=1
    ALLOW_REAL_NOTIFY=1
    RUN_CHANNEL_TESTS=1
"""

from __future__ import annotations

import argparse
import os
import sys
import unittest

from test import (
    test_aicc_list_import,
    test_api_subjects,
    test_architecture,
    test_blacklist_guard,
    test_call_history_api,
    test_channels,
    test_customer_profile_text,
    test_db,
    test_fast,
    test_integration,
    test_job_subject_map,
    test_import_api,
    test_import_service,
    test_phase3,
    test_phase3_db,
    test_profile_field_api,
    test_profile_service,
    test_wecom_cards,
    test_wecom_identity,
)
from test._common import opt_in

SUITES: dict[str, list[type[unittest.TestCase]]] = {
    "fast": [
        test_fast.CompileTest,
        test_fast.ExistingSelftestsTest,
        test_fast.RequiredFilesTest,
        test_fast.ConfigTest,
        test_wecom_identity.ResolveUseridTest,
        test_wecom_identity.AccessTokenTest,
        test_wecom_cards.WecomCardBuilderTest,
        test_wecom_cards.WecomCardParsingTest,
        test_phase3.AdapterContractTest,
        test_phase3.SubjectLinkTest,
        test_phase3.SubjectPropagationTest,
        test_profile_service.ProfileServiceTest,
        test_customer_profile_text.ProfileTextTest,
        test_blacklist_guard.BlocklistErrorTest,
        test_job_subject_map.JobSubjectMapTest,
        test_architecture.PublicLayerDependencyTest,
        test_api_subjects.SubjectApiTest,
        test_profile_field_api.ProfileFieldApiTest,
        test_profile_field_api.ProfileFieldServiceTest,
        test_import_api.ImportApiTest,
        test_import_service.MappingTest,
        test_import_service.ConvertTest,
        test_import_service.EvaluateTest,
        test_import_service.ExecuteTest,
        test_aicc_list_import.PhoneNormalizeTest,
        test_aicc_list_import.TemplateTest,
        test_aicc_list_import.SubjectResolveTest,
        test_aicc_list_import.BlockReasonTest,
        test_call_history_api.CallHistoryApiTest,
    ],
    "db": [
        test_db.DbSchemaTest,
        test_db.SeedDataTest,
        test_db.CleanupTest,
        test_phase3_db.Phase3DbTest,
    ],
    "integration": [
        test_integration.PipelineOnceTest,
    ],
    "channels": [
        test_channels.DingtalkChannelTest,
        test_channels.FeishuChannelTest,
        test_channels.WecomChannelTest,
    ],
}


def build_suite(names: list[str]) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in names:
        for case in SUITES[name]:
            suite.addTests(loader.loadTestsFromTestCase(case))
    return suite


def print_hints() -> None:
    hints: list[str] = []
    if not opt_in("RUN_DB_TESTS"):
        hints.append("db 套件跳过：设置 RUN_DB_TESTS=1 开启")
    if not opt_in("RUN_INTEGRATION_TESTS"):
        hints.append("integration 套件跳过：设置 RUN_INTEGRATION_TESTS=1 开启")
    if not opt_in("ALLOW_REAL_NOTIFY"):
        hints.append("notifier 真发消息跳过：设置 ALLOW_REAL_NOTIFY=1 开启")
    if not opt_in("RUN_CHANNEL_TESTS"):
        hints.append("channels 套件跳过：设置 RUN_CHANNEL_TESTS=1 开启")
    if not opt_in("RUN_DINGTALK_CREATE_FLOW"):
        hints.append("钉钉真实创建任务跳过：设置 RUN_DINGTALK_CREATE_FLOW=1 开启")
    for hint in hints:
        print(f"[HINT] {hint}")


def main() -> int:
    parser = argparse.ArgumentParser(description="项目统一测试入口")
    parser.add_argument(
        "--suite",
        default="fast",
        help="fast / db / integration / channels / all，默认 fast",
    )
    parser.add_argument("--list", action="store_true", help="只列出套件与用例，不执行")
    parser.add_argument("--failfast", action="store_true", help="首个失败即停止")
    parser.add_argument("-v", "--verbosity", type=int, default=2, help="unittest 详细级别")
    args = parser.parse_args()

    requested = [item.strip().lower() for item in args.suite.split(",") if item.strip()]
    if "all" in requested:
        requested = list(SUITES)
    unknown = [item for item in requested if item not in SUITES]
    if unknown:
        print(f"[ERROR] 未知套件：{unknown}；可选：{list(SUITES)} / all")
        return 2

    suite = build_suite(requested)
    if args.list:
        def walk(item: unittest.TestSuite | unittest.TestCase) -> None:
            if isinstance(item, unittest.TestSuite):
                for child in item:
                    walk(child)
            else:
                print(f"{item.id()}")
        walk(suite)
        return 0

    print(f"[INFO] 执行套件：{requested}")
    print_hints()
    runner = unittest.TextTestRunner(verbosity=args.verbosity, failfast=args.failfast)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
