"""已获用户批准的“一知平台受限操作”执行器。

批准范围（2026-11-27 17:00）：
1. 查询类：允许；
2. 创建任务：只允许试一次；
3. 启动任务：只允许启动“111测试”，且必须用已核对的任务 ID。

用法：
    .venv/Scripts/python.exe -m test.approved_yizhi_ops queries
    ALLOW_YIZHI_CREATE=1 .venv/Scripts/python.exe -m test.approved_yizhi_ops create
    ALLOW_YIZHI_START_111=1 .venv/Scripts/python.exe -m test.approved_yizhi_ops start

任何一步都不会自动重试。
"""

from __future__ import annotations

import argparse
import sys

from app.clients import tanyibot
from app.tools.aicc_task import create_call_task, start_call_task
from app.tools.aicc_task_status import build_overview, find_jobs_by_keyword

from test._common import opt_in, run_script, tail

START_JOB_NAME = "111测试"
START_JOB_ID = 1704345643471
CREATE_NAME = "111测试-自动化创建-20261127"
SYSTEM_TYPE = "OUTBOUND"

# 以现有“111测试”的安全配置作为模板，只改任务名。
CREATE_PARAMS = dict(
    name=CREATE_NAME,
    dialog_flow_id=66286,
    phone_number_ids=[62591],
    concurrency_quota=1,
    robot_count=1,
    daily_start_time="12:00:00",
    daily_end_time="18:00:00",
    days_of_week=["TUESDAY", "WEDNESDAY"],
    mode="MANUAL",
    priority=100,
    on_working_days=True,
    description="自动化测试创建，仅一次；不自动外呼。",
)


def run_queries() -> int:
    """只查询一知，不写本地库。"""
    code, output = run_script(
        "scripts/sync_call_records.py",
        "--job",
        str(START_JOB_ID),
        "--days",
        "200",
        "--limit",
        "3",
        "--dry-run",
        timeout=180,
    )
    print("[查询] sync_call_records --dry-run：")
    print(tail(output, 30))
    if code != 0:
        return code

    overview = build_overview(START_JOB_ID, force=True)
    print(f"[查询] 任务概况：id={overview.get('job_id')} name={overview.get('name')!r}")
    print(f"[查询] 状态={overview.get('status')} 总数={overview.get('progress', {}).get('total')}")
    return 0


def verify_start_target() -> dict:
    jobs = find_jobs_by_keyword(START_JOB_NAME)
    exact = [
        job
        for job in jobs
        if str(job.get("name") or "").strip() == START_JOB_NAME
        and int(job.get("id") or 0) == START_JOB_ID
    ]
    if len(exact) != 1:
        raise RuntimeError(
            f"启动目标校验失败：期望唯一任务 {START_JOB_NAME}/{START_JOB_ID}，"
            f"实际匹配 {[(j.get('id'), j.get('name')) for j in jobs]}"
        )
    return exact[0]


def run_create_once() -> int:
    if not opt_in("ALLOW_YIZHI_CREATE"):
        print("[BLOCK] 未设置 ALLOW_YIZHI_CREATE=1，创建任务未执行")
        return 2

    exists = tanyibot.get(
        "/apiEngine/robotCallJob/checkName",
        params={"name": CREATE_NAME, "systemType": SYSTEM_TYPE},
    )
    if exists:
        print(f"[BLOCK] 任务名「{CREATE_NAME}」已存在，按约定不再创建")
        return 2

    print(f"[创建] 唯一一次尝试：{CREATE_NAME}")
    result = create_call_task(**CREATE_PARAMS)
    print(f"[创建] 返回：{result}")
    return 0


def run_start_once() -> int:
    if not opt_in("ALLOW_YIZHI_START_111"):
        print("[BLOCK] 未设置 ALLOW_YIZHI_START_111=1，启动任务未执行")
        return 2

    job = verify_start_target()
    print(f"[启动] 已核对目标：id={job.get('id')} name={job.get('name')!r} status={job.get('status')}")
    result = start_call_task(START_JOB_ID)
    print(f"[启动] 返回：{result}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="已批准的一知平台受限操作")
    parser.add_argument("action", choices=("queries", "create", "start"))
    args = parser.parse_args()
    try:
        if args.action == "queries":
            return run_queries()
        if args.action == "create":
            return run_create_once()
        return run_start_once()
    except Exception as exc:  # noqa: BLE001
        print(f"[FAIL] {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
