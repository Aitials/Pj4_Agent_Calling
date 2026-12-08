"""企业微信阶段 4A · 卡片与回调解析离线单测。

不联网、不需要任何凭证，用于锁定：
- 卡片构造的 card_type / question_key / 按钮 key 契约；
- 真机确认过的回调帧解析（body.event.template_card_event）。
"""

from __future__ import annotations

import json
import unittest

from app.cards import aicc_task_cards_wecom as cards
from app.channels import wecom as channel


class WecomCardBuilderTest(unittest.TestCase):
    def test_filter_card(self) -> None:
        card = cards.build_status_filter(token="t1")
        self.assertEqual(card["card_type"], "multiple_interaction")
        keys = [item["question_key"] for item in card["select_list"]]
        self.assertEqual(keys, ["status_filter", "order_type", "days"])
        self.assertEqual(card["submit_button"]["key"], "task_status_query|t1")
        status = card["select_list"][0]["option_list"]
        self.assertTrue(any(item.get("is_checked") for item in status))

    def test_status_list_caps_options(self) -> None:
        jobs = [
            {"id": index, "name": f"任务{index}", "status_label": "运行中"}
            for index in range(1, 26)
        ]
        card = cards.build_status_list(token="t2", jobs=jobs, page=1)
        options = card["select_list"][0]["option_list"]
        self.assertEqual(len(options), 20)
        self.assertIn("仅显示前 20", card["main_title"]["desc"])
        self.assertEqual(card["submit_button"]["key"], "task_status_pick|t2")
        self.assertEqual(options[0]["id"], "1")

    def test_status_list_empty_is_text_notice(self) -> None:
        card = cards.build_status_list(token="t", jobs=[], page=1)
        self.assertEqual(card["card_type"], "text_notice")
        self.assertIn("card_action", card)

    def test_start_form_keys(self) -> None:
        card = cards.build_start_form(
            token="t3", jobs=[{"id": 7, "name": "演示任务", "status": "RUNNING"}]
        )
        self.assertEqual(card["card_type"], "multiple_interaction")
        question = card["select_list"][0]
        self.assertEqual(question["question_key"], "robot_call_job_id_select")
        self.assertEqual(question["option_list"][0]["id"], "7")
        self.assertEqual(card["submit_button"]["key"], "task_start_step1|t3")

    def test_start_form_empty_offers_refresh(self) -> None:
        card = cards.build_start_form(token="t4", jobs=[])
        self.assertEqual(card["card_type"], "button_interaction")
        self.assertEqual(card["button_list"][0]["key"], "task_form_refresh|t4|start")

    def test_pause_form_keys(self) -> None:
        card = cards.build_pause_form(
            token="t5", jobs=[{"id": 9, "name": "任务", "status_label": "进行中"}]
        )
        self.assertEqual(card["submit_button"]["key"], "task_pause_step1|t5")

    def test_confirm_buttons(self) -> None:
        card = cards.build_task_confirm(
            token="t6", kind="start", fields=[("任务", "A"), ("并发", 5)]
        )
        keys = [button["key"] for button in card["button_list"]]
        self.assertEqual(keys, ["task_form_cancel|t6", "task_start_confirm|t6"])
        # 42035 由 horizontal_content_list 触发，确认卡不得下发该字段
        self.assertNotIn("horizontal_content_list", card)
        self.assertIn("任务：A", card["sub_title_text"])
        self.assertIn("并发：5", card["sub_title_text"])

    def test_confirm_fields_rendered_as_text(self) -> None:
        fields = [(f"字段{index}", index) for index in range(7)]
        for kind in ("start", "pause"):
            card = cards.build_task_confirm(token="t7", kind=kind, fields=fields)
            self.assertNotIn("horizontal_content_list", card)
            for label, value in fields:
                self.assertIn(f"{label}：{value}", card["sub_title_text"])

    def test_confirm_create_returns_unsupported(self) -> None:
        card = cards.build_task_confirm(token="t", kind="create", fields=[])
        self.assertEqual(card["card_type"], "text_notice")
        self.assertIn("暂不支持", card["main_title"]["title"])

    def test_create_placeholders(self) -> None:
        for builder in (cards.build_create_form_step1, cards.build_create_form_step2):
            card = builder(token="t")
            self.assertEqual(card["card_type"], "text_notice")
            self.assertIn("暂不支持", card["main_title"]["title"])

    def test_overview_is_text_notice(self) -> None:
        card = cards.build_status_overview(
            token="t7",
            overview={
                "name": "演示任务",
                "status": "IN_PROCESS",
                "status_label": "进行中",
                "progress": {"completed": 1, "total": 10, "percent": 10.0},
                "call": {"total": 2, "answered": 1, "rate": 50.0},
                "config": {"dialog_flow": "话术A"},
            },
        )
        self.assertEqual(card["card_type"], "text_notice")
        self.assertIn("card_action", card)
        self.assertIn("客户进度：1 / 10", card["sub_title_text"])

    def test_overview_md_renders_fields(self) -> None:
        text = cards.build_status_overview_md(
            overview={
                "name": "演示任务",
                "status": "IN_PROCESS",
                "status_label": "进行中",
                "progress": {"completed": 1, "total": 10, "percent": 10.0, "filtered": 2},
                "call": {
                    "total": 2,
                    "answered": 1,
                    "rate": 50.0,
                    "avg_duration": 12,
                    "hangup_rate": 1.0,
                    "ab_ratio": 3.0,
                    "last_call_date": "2026-12-01",
                },
                "intents": [{"name": "高意向", "count": 5, "share": 50.0}],
                "config": {
                    "next_start": "2026-12-02 10:00:00",
                    "dialog_flow": "话术A",
                    "lines": "线路B",
                    "concurrency": 3,
                    "robot_count": 2,
                    "daily": "09:00-18:00",
                    "days": "周一至周五",
                },
                "hints": ["客户不足"],
                "fetched_at": "2026-12-02 10:00:00",
            }
        )
        self.assertTrue(text.startswith("# 演示任务 · 运行概况"))
        self.assertIn('**状态**：<font color="info">进行中（IN_PROCESS）</font>', text)
        self.assertIn("**客户进度**：1 / 10（10.0%）· 已过滤 2", text)
        self.assertIn('**异常提示**：<font color="warning">客户不足</font>', text)
        self.assertIn("**数据时间**：2026-12-02 10:00:00", text)
        self.assertLessEqual(len(text.encode("utf-8")), 4096)

    def test_overview_md_clips_to_byte_limit(self) -> None:
        text = cards.build_status_overview_md(
            overview={
                "name": "长文本任务",
                "status": "NOT_STARTED",
                "status_label": "未开始",
                "hints": ["哈" * 5000],
            }
        )
        self.assertLessEqual(len(text.encode("utf-8")), 4000)
        # 截断必须落在完整字符边界，回 decode 不报错
        text.encode("utf-8").decode("utf-8")
        self.assertIn("# 长文本任务 · 运行概况", text)
        self.assertIn("未开始", text)

    def test_action_ack_types(self) -> None:
        for card_type in ("button_interaction", "multiple_interaction", "vote_interaction"):
            card = cards.build_action_ack(card_type)
            self.assertEqual(card["card_type"], card_type)
            self.assertIn("ack_noop", json.dumps(card, ensure_ascii=False))


class WecomCardParsingTest(unittest.TestCase):
    """用真机抓到的帧结构做离线回归。"""

    def _frame(self, card_type: str, task_id: str, event_key: str, selected: dict) -> dict:
        items = [
            {"question_key": key, "option_ids": {"option_id": ids}}
            for key, ids in selected.items()
        ]
        return {
            "body": {
                "from": {"userid": "wot-test"},
                "event": {
                    "eventtype": "template_card_event",
                    "template_card_event": {
                        "card_type": card_type,
                        "event_key": event_key,
                        "task_id": task_id,
                        "selected_items": {"selected_item": items},
                    },
                },
            }
        }

    def test_channel_supports_cards(self) -> None:
        self.assertTrue(channel.WecomChannel.supports_cards)
        self.assertTrue(hasattr(channel.WecomChannel, "set_form_handler"))
        self.assertTrue(hasattr(channel.WecomChannel, "_chat_id"))

    def test_card_payload_nested(self) -> None:
        frame = self._frame(
            "multiple_interaction",
            "task-1",
            "task_status_query|tok",
            {"status_filter": ["ALL"], "days": ["15"]},
        )
        payload = channel._card_payload(frame)
        self.assertEqual(payload["task_id"], "task-1")
        self.assertEqual(payload["event_key"], "task_status_query|tok")
        self.assertEqual(channel._card_payload({"body": {}}), {})

    def test_selected_items_flatten(self) -> None:
        frame = self._frame(
            "vote_interaction", "task-2", "task_status_query|tok",
            {"days_of_week": ["mon", "wed"]},
        )
        self.assertEqual(
            channel._selected_items(channel._card_payload(frame)),
            {"days_of_week": ["mon", "wed"]},
        )
        self.assertEqual(channel._selected_items({}), {})

    def test_parse_action_key(self) -> None:
        self.assertEqual(
            channel._parse_action_key("task_status_page|tok|2"),
            ("task_status_page", "tok", "2"),
        )
        self.assertEqual(channel._parse_action_key(""), ("", "", ""))

    def test_build_payload_query(self) -> None:
        value, form_value = channel._build_action_payload(
            "task_status_query",
            "tok",
            "",
            {"status_filter": ["RUNNING"], "order_type": ["CREATE_TIME"], "days": ["7"]},
        )
        self.assertEqual(value, {"token": "tok"})
        self.assertEqual(
            form_value, {"status_filter": "RUNNING", "order_type": "CREATE_TIME", "days": "7"}
        )

    def test_build_payload_start(self) -> None:
        _value, form_value = channel._build_action_payload(
            "task_start_step1", "tok", "", {"robot_call_job_id_select": ["123"]}
        )
        self.assertEqual(form_value, {"robot_call_job_id_select": "123"})

    def test_build_payload_pick(self) -> None:
        value, form_value = channel._build_action_payload(
            "task_status_pick", "tok", "", {"job_pick": ["456"]}
        )
        self.assertEqual(value, {"token": "tok", "job_id": "456"})
        self.assertEqual(form_value, {})

    def test_build_payload_extras(self) -> None:
        self.assertEqual(
            channel._build_action_payload("task_status_page", "tok", "3", {})[0],
            {"token": "tok", "page": "3"},
        )
        self.assertEqual(
            channel._build_action_payload("task_form_refresh", "tok", "pause", {})[0],
            {"token": "tok", "kind": "pause"},
        )
        self.assertEqual(
            channel._build_action_payload("task_status_back", "tok", "list", {})[0],
            {"token": "tok", "to": "list"},
        )


if __name__ == "__main__":
    unittest.main()
