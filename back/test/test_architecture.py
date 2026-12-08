"""架构边界测试：Core 公共层不得依赖企业业务或企业档案资源。"""

from __future__ import annotations

import re
import unittest

from test._common import PROJECT_ROOT

PUBLIC_DIRS = (
    "app/core",
    "app/profiles",
    "app/services",
    "app/repositories",
    "app/tools",
    "app/agents",
)
FORBIDDEN_IMPORTS = (
    "app.profiles.enterprise.repository",
    "app.profiles.enterprise.adapter",
)


class PublicLayerDependencyTest(unittest.TestCase):
    def test_no_enterprise_repository_import(self) -> None:
        violations: list[str] = []
        for directory in PUBLIC_DIRS:
            for path in sorted((PROJECT_ROOT / directory).rglob("*.py")):
                text = path.read_text(encoding="utf-8", errors="replace")
                for forbidden in FORBIDDEN_IMPORTS:
                    if forbidden in text:
                        violations.append(f"{path.relative_to(PROJECT_ROOT)} -> {forbidden}")
        self.assertEqual(violations, [], "公共层出现企业仓储依赖：\n" + "\n".join(violations))

    def test_no_public_customer_profile_sql(self) -> None:
        violations: list[str] = []
        for directory in PUBLIC_DIRS:
            for path in sorted((PROJECT_ROOT / directory).rglob("*.py")):
                text = path.read_text(encoding="utf-8", errors="replace")
                # 只匹配独立表名，排除 query_customer_profile 这类工具函数名
                if re.search(r"(?<![A-Za-z0-9_])customer_profile(?![A-Za-z0-9_])", text):
                    violations.append(str(path.relative_to(PROJECT_ROOT)))
        self.assertEqual(
            violations, [], "公共层出现企业档案原始 SQL/表名：\n" + "\n".join(violations)
        )

    def test_enterprise_assets_removed(self) -> None:
        removed = [
            PROJECT_ROOT / "sql" / "001_create_customer_profile.sql",
            PROJECT_ROOT / "sql" / "012_import_qichacha.py",
            PROJECT_ROOT / "scripts" / "seed_test_customers.py",
        ]
        existing = [str(path.relative_to(PROJECT_ROOT)) for path in removed if path.exists()]
        enterprise_dir = PROJECT_ROOT / "app" / "profiles" / "enterprise"
        if enterprise_dir.exists() and any(enterprise_dir.glob("*.py")):
            existing.append("app/profiles/enterprise/*.py")
        self.assertEqual(existing, [], "Core 仍包含企业专属资源：\n" + "\n".join(existing))

    def test_init_db_has_no_enterprise_profile(self) -> None:
        text = (PROJECT_ROOT / "sql" / "000_init_db.py").read_text(encoding="utf-8")
        self.assertNotIn("customer_profile", text, "Core 初始化脚本不得引用企业档案表")


if __name__ == "__main__":
    unittest.main(verbosity=2)
