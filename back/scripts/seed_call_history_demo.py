"""联系历史演示数据：写入 8 条本地通话与 4 条 AI 分析。

用法：
    .venv\\Scripts\\python.exe scripts\\seed_call_history_demo.py
    .venv\\Scripts\\python.exe scripts\\seed_call_history_demo.py --reset

--reset 只清理本脚本的 DEMO-CALL-* 记录，不影响真实通话。
每次执行都会先清理演示记录的分析结果，避免版本号无限叠加。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.db.mysql import connect  # noqa: E402
from app.repositories import analysis_repo, call_record_repo  # noqa: E402

DEMO_PREFIX = "DEMO-CALL-"

SUBJECT_YUNQI = "77777777-7777-4777-8777-777777777778"
SUBJECT_YUEHAI = "77777777-7777-4777-8777-777777777779"

RECORDS = (
    {
        "record_id": "DEMO-CALL-0001",
        "customer_name": "张先生",
        "customer_phone": "13700000001",
        "local_job_no": "DEMO-JOB-01",
        "provider_job_id": "demo-job-1",
        "call_time": "2026-12-09 10:15:00",
        "duration": 186,
        "call_status": "ANSWERED",
        "status_raw": "ANSWERED",
        "supplier_level": "A类-有意向",
        "intent_level_tag_id": 101,
        "intent_level_code": 1,
        "hangup_by": "REMOTE_HANGUP",
        "chat_round": 12,
        "ring_duration": 6,
        "analysis_basis": "客户主动询问价格与交付周期",
        "customer_concern": "价格,交付周期",
        "first_message": "您好，这里是云启汽车服务，想了解您的采购计划。",
        "last_message": "好的，把资料发我微信。",
        "asr_transcript": (
            "[机器人] 您好，这里是云启汽车服务，想了解您的采购计划。\n"
            "[客户] 你们现在多少钱一台？\n"
            "[机器人] 基础款报价是 12.8 万，具体看配置。\n"
            "[客户] 交付周期呢？我们月底要上线。\n"
            "[机器人] 常规配置两周内可以交付。\n"
            "[客户] 好的，把资料发我微信。"
        ),
        "subject_key": SUBJECT_YUNQI,
        "subject_link_status": "LINKED",
    },
    {
        "record_id": "DEMO-CALL-0002",
        "customer_name": "李女士",
        "customer_phone": "13700000002",
        "local_job_no": "DEMO-JOB-01",
        "provider_job_id": "demo-job-1",
        "call_time": "2026-12-08 15:40:00",
        "duration": 92,
        "call_status": "ANSWERED",
        "status_raw": "ANSWERED",
        "supplier_level": "B类-待跟进",
        "intent_level_tag_id": 101,
        "intent_level_code": 2,
        "hangup_by": "REMOTE_HANGUP",
        "chat_round": 8,
        "ring_duration": 5,
        "analysis_basis": "客户需要先内部讨论",
        "customer_concern": "预算审批",
        "first_message": "您好，这里是粤海物流合作邀约。",
        "last_message": "我先和领导商量一下。",
        "asr_transcript": (
            "[机器人] 您好，这里是粤海物流合作邀约。\n"
            "[客户] 你们主要是做什么线路的？\n"
            "[机器人] 我们做华南到华东的干线运输。\n"
            "[客户] 价格能再优惠吗？我先和领导商量一下。"
        ),
        "subject_key": SUBJECT_YUEHAI,
        "subject_link_status": "LINKED",
    },
    {
        "record_id": "DEMO-CALL-0003",
        "customer_name": "王先生",
        "customer_phone": "13700000003",
        "local_job_no": "DEMO-JOB-02",
        "provider_job_id": "demo-job-2",
        "call_time": "2026-12-07 09:05:00",
        "duration": 45,
        "call_status": "ANSWERED",
        "status_raw": "ANSWERED",
        "supplier_level": "C类-无意向",
        "intent_level_tag_id": 101,
        "intent_level_code": 3,
        "hangup_by": "REMOTE_HANGUP",
        "chat_round": 4,
        "ring_duration": 8,
        "analysis_basis": "客户表示暂时没有需求",
        "customer_concern": "暂无需求",
        "first_message": "您好，想跟您确认一下明年的设备采购计划。",
        "last_message": "暂时没有需求，谢谢。",
        "asr_transcript": (
            "[机器人] 您好，想跟您确认一下明年的设备采购计划。\n"
            "[客户] 暂时没有需求，谢谢。"
        ),
        "subject_key": None,
        "subject_link_status": "UNLINKED",
    },
    {
        "record_id": "DEMO-CALL-0004",
        "customer_name": "赵先生",
        "customer_phone": "13700000004",
        "local_job_no": "DEMO-JOB-02",
        "provider_job_id": "demo-job-2",
        "call_time": "2026-12-06 14:20:00",
        "duration": 0,
        "call_status": "NO_ANSWER",
        "status_raw": "NO_ANSWER",
        "supplier_level": "未接通",
        "hangup_by": "OTHER_HANGUP",
        "chat_round": 0,
        "ring_duration": 32,
        "first_message": "您好，这里是智能外呼。",
        "subject_key": None,
        "subject_link_status": "UNLINKED",
    },
    {
        "record_id": "DEMO-CALL-0005",
        "customer_name": "陈女士",
        "customer_phone": "13700000005",
        "local_job_no": "DEMO-JOB-02",
        "provider_job_id": "demo-job-2",
        "call_time": "2026-12-05 11:10:00",
        "duration": 0,
        "call_status": "NO_ANSWER",
        "status_raw": "NO_ANSWER",
        "supplier_level": "未接通",
        "hangup_by": "OTHER_HANGUP",
        "chat_round": 0,
        "ring_duration": 28,
        "first_message": "您好，这里是智能外呼。",
        "subject_key": None,
        "subject_link_status": "UNLINKED",
    },
    {
        "record_id": "DEMO-CALL-0006",
        "customer_name": "孙先生",
        "customer_phone": "13700000006",
        "local_job_no": "DEMO-JOB-03",
        "provider_job_id": "demo-job-3",
        "call_time": "2026-12-04 16:35:00",
        "duration": 18,
        "call_status": "REJECTED",
        "status_raw": "REJECTED",
        "supplier_level": "明确拒绝",
        "hangup_by": "INITIAL_HANGUP",
        "chat_round": 2,
        "ring_duration": 4,
        "analysis_basis": "客户明确表示不需要",
        "customer_concern": "明确拒绝",
        "first_message": "您好，这里是智能外呼。",
        "last_message": "不需要，不要再打了。",
        "asr_transcript": (
            "[机器人] 您好，这里是智能外呼。\n"
            "[客户] 不需要，不要再打了。"
        ),
        "subject_key": None,
        "subject_link_status": "UNLINKED",
    },
    {
        "record_id": "DEMO-CALL-0007",
        "customer_name": "周先生",
        "customer_phone": "13700000007",
        "local_job_no": "DEMO-JOB-03",
        "provider_job_id": "demo-job-3",
        "call_time": "2026-12-03 10:00:00",
        "duration": 0,
        "call_status": "INVALID",
        "status_raw": "INVALID",
        "supplier_level": "空号",
        "hangup_by": "OTHER_HANGUP",
        "chat_round": 0,
        "ring_duration": 0,
        "subject_key": None,
        "subject_link_status": "UNLINKED",
    },
    {
        "record_id": "DEMO-CALL-0008",
        "customer_name": "吴女士",
        "customer_phone": "13700000008",
        "local_job_no": "DEMO-JOB-03",
        "provider_job_id": "demo-job-3",
        "call_time": "2026-12-02 17:25:00",
        "duration": 0,
        "call_status": "FAILED",
        "status_raw": "FAILED",
        "supplier_level": "呼叫失败",
        "hangup_by": "OTHER_HANGUP",
        "chat_round": 0,
        "ring_duration": 0,
        "subject_key": None,
        "subject_link_status": "UNLINKED",
    },
)

ANALYSES = (
    {
        "record_id": "DEMO-CALL-0001",
        "subject_key": SUBJECT_YUNQI,
        "customer_phone": "13700000001",
        "intent_level": "HIGH",
        "reason": "客户主动询问价格与交付周期，并同意接收资料",
        "quote": "好的，把资料发我微信。",
        "demand": "采购一批设备，月底上线",
        "budget": "未提及",
        "objection": "价格和交付周期",
        "blocked": 0,
        "suggestion": "当天发送报价与交付方案，次日电话回访",
        "best_follow_at": "次日 10:00 前",
        "supplier_level": "A类-有意向",
        "level_consistent": 1,
        "customer_needs": ["采购设备", "月底上线"],
        "concerns": ["价格", "交付周期"],
        "objections": ["价格偏高"],
        "intent_evidence": ["主动询问价格", "同意接收资料"],
        "opening": "张先生您好，我是云启汽车服务的小王，昨天您问到的基础款报价和交付周期，我整理了一版给您。",
        "value_points": [
            "针对月底上线：常规配置两周内交付，可满足您的排期",
            "针对价格：提供基础款与选配两档方案，便于对比",
        ],
        "objection_handling": ["客户说：你们现在多少钱一台？ → 回应：基础款 12.8 万，选配另算，我先发您明细"],
        "next_action": "时间：次日 10:00 前；动作：电话回访确认资料是否收到；目标：约下一步面谈",
        "model": "demo",
    },
    {
        "record_id": "DEMO-CALL-0001",
        "subject_key": SUBJECT_YUNQI,
        "customer_phone": "13700000001",
        "intent_level": "MEDIUM",
        "reason": "客户有需求但预算需内部确认，意向回落",
        "quote": "我先和领导商量一下。",
        "demand": "采购设备",
        "budget": "待确认",
        "objection": "预算审批",
        "blocked": 0,
        "suggestion": "三天后回访，确认预算审批进度",
        "best_follow_at": "三天后",
        "supplier_level": "A类-有意向",
        "level_consistent": 0,
        "customer_needs": ["采购设备"],
        "concerns": ["预算审批"],
        "objections": ["需要内部审批"],
        "intent_evidence": ["需要与领导商量"],
        "opening": "张先生您好，上次给您的方案您和领导看过了吗？",
        "value_points": ["针对预算审批：可提供分期与试用方案"],
        "objection_handling": ["客户说：我先和领导商量一下。 → 回应：理解，我把审批需要的资料一并整理给您"],
        "next_action": "时间：三天后；动作：回访确认审批进度；目标：推进报价确认",
        "model": "demo",
    },
    {
        "record_id": "DEMO-CALL-0002",
        "subject_key": SUBJECT_YUEHAI,
        "customer_phone": "13700000002",
        "intent_level": "MEDIUM",
        "reason": "客户询问线路并希望优惠，需内部讨论",
        "quote": "价格能再优惠吗？我先和领导商量一下。",
        "demand": "华南到华东干线运输",
        "budget": "未提及",
        "objection": "价格",
        "blocked": 0,
        "suggestion": "发送线路报价，三天后回访",
        "best_follow_at": "三天后 14:00",
        "supplier_level": "B类-待跟进",
        "level_consistent": 1,
        "customer_needs": ["干线运输"],
        "concerns": ["价格"],
        "objections": ["价格优惠"],
        "intent_evidence": ["主动询问线路", "提出价格优惠"],
        "opening": "李女士您好，上次您问的华南到华东干线报价，我按优惠档整理好了。",
        "value_points": ["针对价格：月度稳定货量可走阶梯报价"],
        "objection_handling": ["客户说：价格能再优惠吗？ → 回应：可以按货量给阶梯价，我先发您两档对比"],
        "next_action": "时间：三天后 14:00；动作：电话回访；目标：确认报价档位",
        "model": "demo",
    },
    {
        "record_id": "DEMO-CALL-0006",
        "subject_key": None,
        "customer_phone": "13700000006",
        "intent_level": "INVALID",
        "reason": "客户明确拒绝并要求不再联系",
        "quote": "不需要，不要再打了。",
        "demand": "未提及",
        "budget": "未提及",
        "objection": "明确拒绝",
        "blocked": 1,
        "block_reason": "明确拒绝",
        "suggestion": "停止触达，加入禁拨名单",
        "best_follow_at": "不再联系",
        "supplier_level": "明确拒绝",
        "level_consistent": 1,
        "customer_needs": [],
        "concerns": [],
        "objections": ["明确拒绝"],
        "intent_evidence": ["客户要求不要再打"],
        "opening": "（不建议继续外呼）",
        "value_points": [],
        "objection_handling": [],
        "next_action": "时间：无；动作：停止触达；目标：加入禁拨名单",
        "model": "demo",
    },
)


def reset_records() -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM `agent_analysis` WHERE `record_id` LIKE %s",
                (f"{DEMO_PREFIX}%",),
            )
            cur.execute(
                "DELETE FROM `call_record` WHERE `record_id` LIKE %s",
                (f"{DEMO_PREFIX}%",),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def clear_analyses() -> None:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM `agent_analysis` WHERE `record_id` LIKE %s",
                (f"{DEMO_PREFIX}%",),
            )
        conn.commit()
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="写入联系历史演示数据")
    parser.add_argument("--reset", action="store_true", help="先删除全部演示通话")
    args = parser.parse_args()

    if args.reset:
        reset_records()
        print("  - 已清理演示通话与演示分析")
    else:
        clear_analyses()

    for record in RECORDS:
        record.setdefault("subject_link_source", "SYSTEM")
        call_record_repo.upsert_call_record(record)
    print(f"  + 已写入 {len(RECORDS)} 条演示通话")

    for analysis in ANALYSES:
        analysis.setdefault("lead_brief_id", None)
        analysis_repo.save_analysis(**analysis)
    print(f"  + 已写入 {len(ANALYSES)} 条 AI 分析（DEMO-CALL-0001 含两个版本）")
    for record in RECORDS:
        print(f"    - {record['record_id']} | {record['customer_phone']} | {record['call_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
