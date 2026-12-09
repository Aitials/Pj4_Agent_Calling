"""架构边界测试：公共层不得依赖具体档案版本实现。

version 分支允许存在 app/profiles/versions/** 适配器，但：
    - 公共层（core/services/repositories/tools/agents）不得直接 import 具体版本仓储；
    - 只有 app/profiles/bootstrap.py 可以 import 具体版本适配器；
    - 具体版本适配器不得使用旧 customer_profile / basic_profile 表；
    - 公共层不得出现旧档案表原始 SQL。
"""

from __future__ import annotations

import re
import unittest

from test._common import PROJECT_ROOT

PUBLIC_DIRS = (
    "app/core",
    "app/services",
    "app/repositories",
    "app/tools",
    "app/agents",
)
PROFILE_DIR = PROJECT_ROOT / "app" / "profiles"
VERSIONS_DIR = PROFILE_DIR / "versions"
VERSION_IMPORT_PREFIX = "app.profiles.versions."
LEGACY_TABLE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(customer_profile|basic_profile)(?![A-Za-z0-9_])"
)


def _python_files(directory: str) -> list:
    return sorted((PROJECT_ROOT / directory).rglob("*.py"))


class PublicLayerDependencyTest(unittest.TestCase):
    def test_no_version_repository_import(self) -> None:
        violations: list[str] = []
        for directory in PUBLIC_DIRS:
            for path in _python_files(directory):
                text = path.read_text(encoding="utf-8", errors="replace")
                if VERSION_IMPORT_PREFIX in text:
                    violations.append(str(path.relative_to(PROJECT_ROOT)))
        self.assertEqual(
            violations,
            [],
            "公共层出现具体档案版本依赖：\n" + "\n".join(violations),
        )

    def test_no_public_customer_profile_sql(self) -> None:
        violations: list[str] = []
        for directory in PUBLIC_DIRS:
            for path in _python_files(directory):
                text = path.read_text(encoding="utf-8", errors="replace")
                # 只匹配独立表名，排除 query_customer_profile 这类工具函数名
                if LEGACY_TABLE_RE.search(text):
                    violations.append(str(path.relative_to(PROJECT_ROOT)))
        self.assertEqual(
            violations, [], "公共层出现旧档案表原始 SQL/表名：\n" + "\n".join(violations)
        )

    def test_profile_versions_layout(self) -> None:
        removed = [
            PROJECT_ROOT / "sql" / "001_create_customer_profile.sql",
            PROJECT_ROOT / "sql" / "012_import_qichacha.py",
            PROJECT_ROOT / "scripts" / "seed_test_customers.py",
        ]
        existing = [str(path.relative_to(PROJECT_ROOT)) for path in removed if path.exists()]

        enterprise_dir = PROFILE_DIR / "enterprise"
        if enterprise_dir.exists() and any(enterprise_dir.glob("*.py")):
            existing.append("app/profiles/enterprise/*.py")

        self.assertEqual(existing, [], "仍包含旧企业专属资源：\n" + "\n".join(existing))

        if VERSIONS_DIR.exists():
            version_dirs = sorted(
                path
                for path in VERSIONS_DIR.iterdir()
                if path.is_dir() and not path.name.startswith("__")
            )
            for version_dir in version_dirs:
                self.assertTrue(
                    (version_dir / "adapter.py").exists(),
                    f"版本目录缺少 adapter.py：{version_dir.relative_to(PROJECT_ROOT)}",
                )

    def test_only_bootstrap_imports_version_adapters(self) -> None:
        violations: list[str] = []
        for path in sorted(PROFILE_DIR.rglob("*.py")):
            relative = path.relative_to(PROJECT_ROOT)
            if relative.as_posix() == "app/profiles/bootstrap.py":
                continue
            if "app/profiles/versions/" in relative.as_posix():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if VERSION_IMPORT_PREFIX in text:
                violations.append(str(relative))
        self.assertEqual(
            violations,
            [],
            "只有 app/profiles/bootstrap.py 可以 import 具体版本适配器：\n"
            + "\n".join(violations),
        )

    def test_version_adapters_do_not_use_legacy_tables(self) -> None:
        violations: list[str] = []
        if VERSIONS_DIR.exists():
            for path in sorted(VERSIONS_DIR.rglob("*.py")):
                text = path.read_text(encoding="utf-8", errors="replace")
                if LEGACY_TABLE_RE.search(text):
                    violations.append(str(path.relative_to(PROJECT_ROOT)))
        self.assertEqual(
            violations,
            [],
            "具体版本适配器不得使用旧 customer_profile / basic_profile 表：\n"
            + "\n".join(violations),
        )

    def test_init_db_has_no_enterprise_profile(self) -> None:
        text = (PROJECT_ROOT / "sql" / "000_init_db.py").read_text(encoding="utf-8")
        self.assertNotIn("customer_profile", text, "Core 初始化脚本不得引用企业档案表")


if __name__ == "__main__":
    unittest.main(verbosity=2)
