"""BOT 维度 AI 分析准入：BOT 信息解析、配置读写与入队判定。"""

from __future__ import annotations

import logging

from app.clients import aicc_call_record, tanyibot, tanyibot_openapi
from app.core import cache
from app.repositories import bot_analysis_rule_repo

log = logging.getLogger("bot_analysis_service")

TAG_LEVELS_TTL = 86400
JOB_BOT_TTL = 3600
BOT_TASKS_TTL = 300


def _to_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _tag_levels_from_rows(rows) -> list[dict]:
    levels: list[dict] = []
    seen: set[int] = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        code = _to_int(row.get("code"))
        if code is None or code in seen:
            continue
        seen.add(code)
        levels.append({"code": code, "name": str(row.get("name") or f"{code} 级")})
    levels.sort(key=lambda item: item["code"])
    return levels


def get_tag_levels(tag_id: int | None) -> list[dict]:
    """取某意向标签组的等级列表 [{code, name}]，带缓存。"""
    tag_id_num = _to_int(tag_id)
    if not tag_id_num:
        return []
    key = f"aicc:opts:intent_tag_levels:{tag_id_num}"
    cached = cache.get_json(key)
    if isinstance(cached, list):
        return cached
    levels: list[dict] = []
    try:
        data = tanyibot.get(
            "/apiEngine/intentLevelTag/getIntentLevelTag",
            params={"intentLevelTagId": tag_id_num, "systemType": "CALL_OUT"},
        ) or {}
        if isinstance(data, dict):
            rows = (
                data.get("details")
                or data.get("intentLevelTagDetailList")
                or data.get("list")
                or data.get("content")
                or []
            )
            levels = _tag_levels_from_rows(rows)
    except Exception as exc:  # noqa: BLE001
        log.warning("拉取意向标签组 %s 等级失败：%s", tag_id_num, exc)
    if not levels:
        try:
            groups = aicc_call_record.list_intent_groups()
            group = next(
                (
                    item
                    for item in groups
                    if _to_int(item.get("intentLevelTagId")) == tag_id_num
                ),
                None,
            )
            rows = (group or {}).get("details") or (group or {}).get(
                "intentLevelTagDetailList"
            ) or []
            levels = _tag_levels_from_rows(rows)
        except Exception as exc:  # noqa: BLE001
            log.warning("回退拉取意向标签组 %s 失败：%s", tag_id_num, exc)
    if levels:
        cache.set_json(key, levels, TAG_LEVELS_TTL)
    return levels


def _scan_tasks() -> list[dict]:
    """扫描一知任务列表，提炼每个任务关联的 BOT 及意向标签组。"""
    key = "aicc:opts:bot_analysis_tasks"
    cached = cache.get_json(key)
    if isinstance(cached, list):
        return cached
    rows: list[dict] = []
    try:
        for page in range(1, 11):
            data = tanyibot_openapi.get(
                "/apiOpen/v1/job/getJobs", params={"pageNum": page, "pageSize": 100}
            ) or {}
            content = data.get("content") or []
            for row in content:
                if not isinstance(row, dict) or not row.get("robotCallJobId"):
                    continue
                if str(row.get("status") or "") == "ARCHIVED":
                    continue
                rows.append(
                    {
                        "job_id": _to_int(row.get("robotCallJobId")) or 0,
                        "bot_id": _to_int(row.get("dialogFlowId")),
                        "bot_name": str(row.get("dialogFlowName") or "").strip(),
                        "intent_level_tag_id": _to_int(row.get("intentLevelTagId")),
                    }
                )
            if page >= int(data.get("pages") or 1) or not content:
                break
    except Exception as exc:  # noqa: BLE001
        log.warning("扫描任务获取 BOT 列表失败：%s", exc)
        return []
    if rows:
        cache.set_json(key, rows, BOT_TASKS_TTL)
    return rows


def bot_options() -> list[dict]:
    """从任务列表汇总 BOT：bot_id、bot_name、对应标签组与等级。"""
    bots: dict[int, dict] = {}
    for task in _scan_tasks():
        bot_id = task.get("bot_id")
        if not bot_id:
            continue
        item = bots.setdefault(
            int(bot_id),
            {
                "bot_id": int(bot_id),
                "bot_name": "",
                "tag_ids": [],
            },
        )
        name = str(task.get("bot_name") or "").strip()
        if name and (not item["bot_name"] or item["bot_name"] == f"BOT-{bot_id}"):
            item["bot_name"] = name
        tag_id = task.get("intent_level_tag_id")
        if tag_id and tag_id not in item["tag_ids"]:
            item["tag_ids"].append(tag_id)

    result: list[dict] = []
    for bot_id in sorted(bots):
        item = bots[bot_id]
        tag_ids: list[int] = item.pop("tag_ids")
        bot = {
            "bot_id": bot_id,
            "bot_name": item["bot_name"] or f"BOT-{bot_id}",
            "intent_level_tag_id": tag_ids[0] if tag_ids else None,
        }
        levels: list[dict] = []
        seen: set[int] = set()
        for tag_id in tag_ids:
            for level in get_tag_levels(tag_id):
                if level["code"] in seen:
                    continue
                seen.add(level["code"])
                levels.append(level)
        levels.sort(key=lambda level: level["code"])
        bot["intent_levels"] = levels
        result.append(bot)
    return result


def list_rules_view() -> dict:
    bots = bot_options()
    saved = bot_analysis_rule_repo.list_rules()
    items: list[dict] = []
    seen: set[int] = set()
    for bot in bots:
        bot_id = int(bot["bot_id"])
        seen.add(bot_id)
        rule = saved.get(bot_id)
        tag_id = (
            rule.get("intent_level_tag_id")
            if rule and rule.get("intent_level_tag_id")
            else bot.get("intent_level_tag_id")
        )
        levels = get_tag_levels(tag_id)
        if not levels:
            levels = bot.get("intent_levels") or []
        items.append(
            {
                "bot_id": bot_id,
                "bot_name": (rule or {}).get("bot_name") or bot.get("bot_name") or f"BOT-{bot_id}",
                "intent_level_tag_id": tag_id,
                "intent_levels": levels,
                "configured": rule is not None,
                "allowed_intent_codes": rule["allowed_intent_codes"] if rule else [],
                "min_duration_seconds": rule["min_duration_seconds"] if rule else 0,
                "updated_at": (
                    rule["updated_at"].strftime("%Y-%m-%d %H:%M:%S")
                    if rule and rule.get("updated_at")
                    else ""
                ),
            }
        )
    for bot_id, rule in saved.items():
        if bot_id in seen:
            continue
        tag_id = rule.get("intent_level_tag_id")
        items.append(
            {
                "bot_id": bot_id,
                "bot_name": rule.get("bot_name") or f"BOT-{bot_id}",
                "intent_level_tag_id": tag_id,
                "intent_levels": get_tag_levels(tag_id),
                "configured": True,
                "allowed_intent_codes": rule["allowed_intent_codes"],
                "min_duration_seconds": rule["min_duration_seconds"],
                "updated_at": (
                    rule["updated_at"].strftime("%Y-%m-%d %H:%M:%S")
                    if rule.get("updated_at")
                    else ""
                ),
            }
        )
    items.sort(key=lambda item: item["bot_id"])
    return {"items": items}


def save_rule(payload: dict) -> dict:
    bot_id = _to_int(payload.get("bot_id"))
    if not bot_id or bot_id <= 0:
        raise ValueError("BOT ID 不合法")
    try:
        min_duration = int(payload.get("min_duration_seconds") or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("最小时长必须是非负整数") from exc
    if min_duration < 0:
        raise ValueError("最小时长必须是非负整数")
    allowed_codes: list[int] = []
    for value in payload.get("allowed_intent_codes") or []:
        code = _to_int(value)
        if code is None:
            raise ValueError("意向等级不合法")
        if code not in allowed_codes:
            allowed_codes.append(code)

    bot = next((item for item in bot_options() if int(item["bot_id"]) == bot_id), None)
    bot_name = str(payload.get("bot_name") or (bot or {}).get("bot_name") or f"BOT-{bot_id}").strip()
    raw_tag_id = payload.get("intent_level_tag_id")
    tag_id = _to_int(raw_tag_id)
    if tag_id is None and bot:
        tag_id = _to_int(bot.get("intent_level_tag_id"))
    levels = get_tag_levels(tag_id)
    if not levels and bot:
        levels = bot.get("intent_levels") or []
    if levels and allowed_codes:
        known = {int(level["code"]) for level in levels}
        unknown = [code for code in allowed_codes if code not in known]
        if unknown:
            raise ValueError(f"意向等级不属于该 BOT 的标签组：{unknown}")
    bot_analysis_rule_repo.save_rule(
        bot_id,
        bot_name,
        tag_id,
        allowed_codes,
        min_duration,
    )
    return {
        "bot_id": bot_id,
        "bot_name": bot_name,
        "intent_level_tag_id": tag_id,
        "allowed_intent_codes": allowed_codes,
        "min_duration_seconds": min_duration,
    }


def delete_rule(bot_id: int) -> dict:
    bot_id_num = _to_int(bot_id)
    if not bot_id_num or bot_id_num <= 0:
        raise ValueError("BOT ID 不合法")
    bot_analysis_rule_repo.delete_rule(bot_id_num)
    return {"bot_id": bot_id_num, "reset": True}


def resolve_bot(provider_job_id) -> tuple[int | None, str]:
    """按一知任务 ID 解析该任务使用的 BOT（dialogFlowId / 名称），带缓存。"""
    job_id = _to_int(provider_job_id)
    if not job_id:
        return None, ""
    key = f"aicc:jobbot:{job_id}"
    cached = cache.get_json(key)
    if isinstance(cached, dict):
        return _to_int(cached.get("bot_id")), str(cached.get("bot_name") or "")
    try:
        data = tanyibot_openapi.get(
            "/apiOpen/v1/job/getJobDetail", params={"robotCallJobId": job_id}
        ) or {}
        job = data.get("robotCallJob") if isinstance(data, dict) else {}
        job = job if isinstance(job, dict) else {}
        bot_id = _to_int(job.get("dialogFlowId") or data.get("dialogFlowId"))
        bot_name = str(job.get("dialogFlowName") or data.get("dialogFlowName") or "").strip()
    except Exception as exc:  # noqa: BLE001
        log.warning("解析任务 %s 的 BOT 信息失败：%s", job_id, exc)
        hit = next((row for row in _scan_tasks() if row["job_id"] == job_id), None)
        if not hit:
            return None, ""
        bot_id, bot_name = hit["bot_id"], hit["bot_name"]
    if bot_id:
        cache.set_json(key, {"bot_id": bot_id, "bot_name": bot_name}, JOB_BOT_TTL)
    return bot_id, bot_name


def should_enter_analysis(
    record: dict, *, bot_id: int | None = None
) -> tuple[bool, str]:
    """按 BOT 配置决定是否进入 AI 分析队列。

    兜底（返回 True）：
    - 该 BOT 没有配置规则；
    - 通话的一知意向为空/未知（无 code、标签组不匹配或 code 不在该标签组已知等级中）。
    配置存在且意向明确时：时长与意向白名单同时满足才入队；
    意向白名单为空表示不限等级，只校验时长（定义二）。
    """
    code = _to_int(record.get("intent_level_code"))
    if code is None:
        return True, "FALLBACK_NO_INTENT"
    bot_id_num = _to_int(bot_id if bot_id is not None else record.get("bot_id"))
    if not bot_id_num and record.get("provider_job_id"):
        try:
            bot_id_num, _ = resolve_bot(record.get("provider_job_id"))
        except Exception:  # noqa: BLE001
            bot_id_num = None
    if not bot_id_num:
        return True, "FALLBACK_NO_RULE"
    rule = bot_analysis_rule_repo.get_rule(bot_id_num)
    if not rule:
        return True, "FALLBACK_NO_RULE"

    rule_tag = _to_int(rule.get("intent_level_tag_id"))
    record_tag = _to_int(record.get("intent_level_tag_id"))
    if rule_tag and (record_tag is None or record_tag != rule_tag):
        return True, "FALLBACK_UNKNOWN_INTENT"
    levels = get_tag_levels(rule_tag or record_tag)
    if levels:
        known = {int(level["code"]) for level in levels}
        if code not in known:
            return True, "FALLBACK_UNKNOWN_INTENT"

    min_duration = int(rule.get("min_duration_seconds") or 0)
    duration = int(record.get("duration") or 0)
    if min_duration > 0 and duration < min_duration:
        return False, "DURATION"
    allowed = rule.get("allowed_intent_codes") or []
    if allowed and code not in allowed:
        return False, "INTENT"
    return True, "MATCH"
