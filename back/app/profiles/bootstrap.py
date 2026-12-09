"""启动时注册内置档案适配器。

入口必须先调用 register_builtin_adapters()，再调用 validate_profile_version()。
"""

from __future__ import annotations

from app.profiles.registry import register_adapter
from app.profiles.versions.demo_v1.adapter import DemoV1Adapter


def register_builtin_adapters() -> None:
    register_adapter(DemoV1Adapter())
