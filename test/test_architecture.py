"""架构边界测试：公共层不得直接依赖企业仓储。"""

from __future__ import annotations

import unittest

from test._common import PROJECT_ROOT

PUBLIC_DIRS = ("app/services", "app/repositories", "app/tools", "app/agents")
FORBIDDEN_IMPORTS = (
    "app.repositories.customer_repo",
    "app.profiles.enterprise.repository",
    "app.profiles.enterprise.adapter",
)
# 兼容层自身与适配器内部允许出现企业实现
ALLOW_FILES = {
    PROJECT_ROOT / "app" / "repositories" / "customer_repo.py",
}


class PublicLayerDependencyTest(unittest.TestCase):
    def test_no_enterprise_repository_import(self) -> None:
        violations: list[str] = []
        for directory in PUBLIC_DIRS:
            for path in sorted((PROJECT_ROOT / directory).rglob("*.py")):
                if path in ALLOW_FILES:
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                for forbidden in FORBIDDEN_IMPORTS:
                    if forbidden in text:
                        violations.append(f"{path.relative_to(PROJECT_ROOT)} -> {forbidden}")
        self.assertEqual(violations, [], "公共层出现企业仓储依赖：\n" + "\n".join(violations))

    def test_no_public_customer_profile_sql(self) -> None:
        violations: list[str] = []
        for directory in PUBLIC_DIRS:
            for path in sorted((PROJECT_ROOT / directory).rglob("*.py")):
                if path in ALLOW_FILES:
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                if "`customer_profile`" in text:
                    violations.append(str(path.relative_to(PROJECT_ROOT)))
        self.assertEqual(
            violations, [], "公共层出现企业档案原始 SQL/表名：\n" + "\n".join(violations)
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
