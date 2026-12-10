"""阶段 4：主体档案文本渲染测试（不写数据库）。"""

from __future__ import annotations

import unittest

from app.agents.customer_agent import _profile_text


def _context() -> dict:
    return {
        "subject": {
            "subject_key": "77777777-7777-4777-8777-777777777778",
            "version": "DEMO_V1",
            "subject_name": "云启汽车服务有限公司",
            "note": "阶段 1 测试数据 02",
            "is_blacklist": 0,
        },
        "profile_attributes": [
            {
                "key": "field_01",
                "name": "示例名称",
                "type": "STRING",
                "description": "测试字段：主体名称示例",
                "value": "云启汽车服务有限公司",
            },
            {
                "key": "field_02",
                "name": "注册资本",
                "type": "STRING",
                "description": "测试字段：注册资本原始展示文本",
                "value": "300万元人民币",
            },
            {
                "key": "field_03",
                "name": "经营范围",
                "type": "TEXT",
                "description": "测试字段：经营范围描述",
                "value": "汽车销售、汽车维修",
            },
            {
                "key": "field_04",
                "name": "成立日期",
                "type": "DATE",
                "description": "测试字段：成立日期，ISO 日期字符串",
                "value": "2021-03-15",
            },
            {
                "key": "field_05",
                "name": "员工人数",
                "type": "INTEGER",
                "description": "测试字段：员工人数",
                "value": 80,
            },
        ],
        "contacts": [
            {
                "phone": "13800000002",
                "phone_type": "MOBILE",
                "is_primary": 1,
                "is_blacklist": 0,
                "contact_name": "张明",
            }
        ],
        "call_statistics": {
            "call_times": 2,
            "best_intent_level": "HIGH",
            "last_intent_level": "MEDIUM",
        },
    }


class ProfileTextTest(unittest.TestCase):
    def test_renders_dynamic_fields(self) -> None:
        text = _profile_text(_context())
        self.assertIn("【客户基本信息】", text)
        self.assertIn("主体名称：云启汽车服务有限公司", text)
        self.assertIn("档案版本：DEMO_V1", text)
        self.assertIn("【扩展档案】", text)
        self.assertIn("注册资本：300万元人民币", text)
        self.assertIn(
            "字段说明：测试字段：注册资本原始展示文本（类型：STRING）",
            text,
        )
        self.assertIn("经营范围：汽车销售、汽车维修", text)
        self.assertIn("员工人数：80", text)
        self.assertIn("【联系方式】", text)
        self.assertIn("13800000002", text)
        self.assertIn("主号码", text)
        self.assertIn("联系人：张明", text)
        self.assertIn("【通话统计】", text)
        self.assertIn("累计外呼：2 次", text)
        self.assertIn("历史最高意向：高意向", text)
        self.assertIn("最近意向：中意向", text)

    def test_skips_empty_values(self) -> None:
        context = _context()
        context["profile_attributes"] = [
            {"name": "空值", "type": "STRING", "description": "x", "value": None},
            {"name": "空字符串", "type": "STRING", "description": "x", "value": "  "},
            {"name": "有效字段", "type": "STRING", "description": "x", "value": "有效值"},
        ]
        text = _profile_text(context)
        self.assertNotIn("空值：", text)
        self.assertNotIn("空字符串：", text)
        self.assertIn("有效字段：有效值", text)

    def test_empty_attributes(self) -> None:
        context = _context()
        context["profile_attributes"] = []
        text = _profile_text(context)
        self.assertIn("【扩展档案】\n（无）", text)

    def test_flat_profile_fallback(self) -> None:
        flat = {
            "subject_name": "旧结构主体",
            "version": "DEMO_V1",
            "call_times": 1,
            "best_intent_level": "HIGH",
            "last_intent_level": None,
            "note": "备注",
            "contacts": [{"phone": "13800000001", "is_primary": 1}],
        }
        text = _profile_text(flat)
        self.assertIn("主体名称：旧结构主体", text)
        self.assertIn("档案版本：DEMO_V1", text)
        self.assertIn("历史最高意向：高意向", text)
        self.assertIn("13800000001", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
