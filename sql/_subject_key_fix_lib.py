"""公共表 subject_key 解耦/纠偏共享工具。

供 036（未执行过旧迁移的库）和 038（已执行旧 036 的库）复用。
所有步骤幂等：列、索引存在时跳过；只填空值 UUID，不覆盖已有主体 ID。
"""

from __future__ import annotations

import uuid

import pymysql


def columns(cur, table: str) -> set[str]:
    cur.execute(
        "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s",
        (table,),
    )
    return {row["COLUMN_NAME"] for row in cur.fetchall()}


def table_exists(cur, table: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s",
        (table,),
    )
    return int(cur.fetchone()["c"] or 0) > 0


def index_columns(cur, table: str) -> dict[str, tuple[str, ...]]:
    cur.execute(
        "SELECT INDEX_NAME, COLUMN_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s "
        "ORDER BY INDEX_NAME, SEQ_IN_INDEX",
        (table,),
    )
    result: dict[str, list[str]] = {}
    for row in cur.fetchall():
        result.setdefault(row["INDEX_NAME"], []).append(row["COLUMN_NAME"])
    return {name: tuple(cols) for name, cols in result.items()}


def drop_index(cur, table: str, name: str) -> None:
    if name in index_columns(cur, table):
        cur.execute(f"ALTER TABLE `{table}` DROP INDEX `{name}`")
        print(f"  - {table} 删除索引 {name}")


def ensure_index(
    cur,
    table: str,
    name: str,
    columns_sql: str,
    expected: tuple[str, ...],
    *,
    unique: bool = False,
) -> None:
    existing = index_columns(cur, table)
    if existing.get(name) == expected:
        print(f"  = {table} 索引 {name} 已正确，跳过")
        return
    if name in existing:
        cur.execute(f"ALTER TABLE `{table}` DROP INDEX `{name}`")
        print(f"  - {table} 重建索引 {name}")
    kind = "UNIQUE KEY" if unique else "KEY"
    cur.execute(f"ALTER TABLE `{table}` ADD {kind} `{name}` ({columns_sql})")
    print(f"  + {table} 新增 {kind} {name} ({columns_sql})")


def ensure_migration_log(cur) -> None:
    cur.execute(
        "CREATE TABLE IF NOT EXISTS `schema_migration_log` ("
        "  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,"
        "  `version` VARCHAR(16) NOT NULL,"
        "  `step` VARCHAR(64) NOT NULL,"
        "  `status` VARCHAR(16) NOT NULL,"
        "  `started_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,"
        "  `finished_at` DATETIME DEFAULT NULL,"
        "  `error` TEXT DEFAULT NULL,"
        "  `details` JSON DEFAULT NULL,"
        "  PRIMARY KEY (`id`),"
        "  KEY `idx_version_step` (`version`, `step`),"
        "  KEY `idx_status` (`status`)"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci "
        "COMMENT='迁移审计日志（技术表）'"
    )


def log_start(cur, version: str, step: str) -> int:
    cur.execute(
        "INSERT INTO `schema_migration_log` (`version`,`step`,`status`) VALUES (%s,%s,'STARTED')",
        (version, step),
    )
    return int(cur.lastrowid)


def log_done(cur, log_id: int, details: dict | None = None) -> None:
    import json

    cur.execute(
        "UPDATE `schema_migration_log` SET `status`='DONE', `finished_at`=NOW(), `details`=%s "
        "WHERE `id`=%s",
        (json.dumps(details or {}, ensure_ascii=False), log_id),
    )


def log_failed(cur, log_id: int, error: str) -> None:
    cur.execute(
        "UPDATE `schema_migration_log` SET `status`='FAILED', `finished_at`=NOW(), `error`=%s "
        "WHERE `id`=%s",
        (str(error)[:4000], log_id),
    )


def ensure_profile_subject_key(cur, version: str) -> int:
    """企业档案增加内部 subject_key（UUID v4），只填空值。

    纯公共 Core 没有 customer_profile，直接跳过并记录审计。
    """
    log_id = log_start(cur, version, "customer_profile.subject_key")
    try:
        if not table_exists(cur, "customer_profile"):
            print("  = customer_profile 不存在（纯公共 Core），跳过企业档案 subject_key")
            log_done(cur, log_id, {"skipped": True})
            return 0

        if "subject_key" not in columns(cur, "customer_profile"):
            cur.execute(
                "ALTER TABLE `customer_profile` ADD COLUMN `subject_key` VARCHAR(36) DEFAULT NULL "
                "COMMENT '本地主体唯一 ID（UUID v4）' AFTER `id`"
            )
            print("  + customer_profile 新增 subject_key")

        cur.execute(
            "SELECT `id` FROM `customer_profile` "
            "WHERE `subject_key` IS NULL OR `subject_key` = ''"
        )
        ids = [int(row["id"]) for row in cur.fetchall()]
        for row_id in ids:
            cur.execute(
                "UPDATE `customer_profile` SET `subject_key`=%s WHERE `id`=%s",
                (str(uuid.uuid4()), row_id),
            )
        print(f"  ~ customer_profile 生成 subject_key：{len(ids)} 行")

        ensure_index(
            cur,
            "customer_profile",
            "uk_customer_subject",
            "`subject_key`",
            ("subject_key",),
            unique=True,
        )
        cur.execute(
            "ALTER TABLE `customer_profile` MODIFY COLUMN `subject_key` VARCHAR(36) NOT NULL "
            "COMMENT '本地主体唯一 ID（UUID v4）'"
        )
        log_done(cur, log_id, {"generated": len(ids)})
        return len(ids)
    except Exception as exc:
        log_failed(cur, log_id, str(exc))
        raise


def ensure_import_batch(cur, version: str) -> None:
    log_id = log_start(cur, version, "import_batch.subject_count")
    try:
        cols = columns(cur, "import_batch")
        if "company_count" in cols and "subject_count" not in cols:
            cur.execute(
                "ALTER TABLE `import_batch` RENAME COLUMN `company_count` TO `subject_count`"
            )
            print("  - import_batch.company_count → subject_count")
        if "subject_type" not in columns(cur, "import_batch"):
            cur.execute(
                "ALTER TABLE `import_batch` ADD COLUMN `subject_type` VARCHAR(16) DEFAULT NULL "
                "COMMENT '主体类型：ENTERPRISE/BASIC/VEHICLE' AFTER `subject_count`"
            )
            print("  + import_batch 新增 subject_type")
        log_done(cur, log_id)
    except Exception as exc:
        log_failed(cur, log_id, str(exc))
        raise


def relax_legacy_credit(cur, table: str) -> None:
    """迁移期历史列 credit_code 允许为空，避免新记录必须回填外部标识。"""
    if "credit_code" not in columns(cur, table):
        return
    cur.execute(
        f"ALTER TABLE `{table}` MODIFY COLUMN `credit_code` VARCHAR(32) DEFAULT NULL "
        "COMMENT '迁移期历史列（外部业务标识），阶段三后移除'"
    )


def ensure_dispatch_subject_name(cur, version: str) -> None:
    """dispatch_notice.company_name → subject_name（保留迁移期语义）。"""
    log_id = log_start(cur, version, "dispatch_notice.subject_name")
    try:
        cols = columns(cur, "dispatch_notice")
        if "company_name" in cols and "subject_name" not in cols:
            cur.execute(
                "ALTER TABLE `dispatch_notice` RENAME COLUMN `company_name` TO `subject_name`"
            )
            print("  - dispatch_notice.company_name → subject_name")
        log_done(cur, log_id)
    except Exception as exc:
        log_failed(cur, log_id, str(exc))
        raise


def rework_public_table(
    cur,
    version: str,
    table: str,
    *,
    nullable: bool,
    legacy_index: str | None = None,
    legacy_columns_sql: str = "`credit_code`",
    legacy_expected: tuple[str, ...] = ("credit_code",),
    subject_index: str | None = None,
    subject_columns_sql: str = "`subject_key`",
    subject_expected: tuple[str, ...] = ("subject_key",),
    unique_index: str | None = None,
    unique_columns_sql: str = "`subject_key`, `phone`",
    unique_expected: tuple[str, ...] = ("subject_key", "phone"),
) -> None:
    """把一张公共表从旧/中间状态纠偏为目标状态。"""
    log_id = log_start(cur, version, f"{table}.subject_key")
    try:
        cols = columns(cur, table)
        has_credit = "credit_code" in cols
        has_subject = "subject_key" in cols

        if has_subject and not has_credit:
            # 需要区分“旧 036 中间状态”和“新装库最终结构”：
            # 中间状态的 subject_key 存的是 credit_code（长度通常不是 36）；
            # 最终结构的 subject_key 已经是 UUID（36 位）。
            cur.execute(
                f"SELECT COUNT(*) AS c FROM `{table}` "
                "WHERE `subject_key` IS NOT NULL AND CHAR_LENGTH(`subject_key`) <> 36"
            )
            bad_length = int(cur.fetchone()["c"] or 0)
            if bad_length:
                cur.execute(
                    f"ALTER TABLE `{table}` RENAME COLUMN `subject_key` TO `credit_code`"
                )
                print(f"  - {table}.subject_key → credit_code（还原外部标识）")
                has_credit = True
                has_subject = False
            else:
                print(f"  = {table} 已是 UUID 结构且无 legacy credit_code，跳过改名")

        if not has_subject:
            cur.execute(
                f"ALTER TABLE `{table}` ADD COLUMN `subject_key` VARCHAR(36) DEFAULT NULL "
                "COMMENT '主体业务键（UUID v4）' AFTER `id`"
            )
            print(f"  + {table} 新增 subject_key")
            has_subject = True

        if has_credit:
            if table_exists(cur, "customer_profile"):
                cur.execute(
                    f"UPDATE `{table}` t JOIN `customer_profile` p ON p.`credit_code` = t.`credit_code` "
                    "SET t.`subject_key` = p.`subject_key` "
                    "WHERE t.`credit_code` IS NOT NULL "
                    "  AND (t.`subject_key` IS NULL OR t.`subject_key` = '' "
                    "       OR CHAR_LENGTH(t.`subject_key`) <> 36)"
                )
                print(f"  ~ {table} 回填 subject_key：{cur.rowcount} 行")
            else:
                print(f"  = customer_profile 不存在（纯公共 Core），跳过 {table} 回填")
        else:
            print(f"  = {table} 无 legacy credit_code，跳过回填")

        drop_index(cur, table, "uk_phone")
        if unique_index:
            existing = index_columns(cur, table)
            if existing.get(unique_index) == unique_expected:
                print(f"  = {table} 唯一键 {unique_index} 已正确，跳过")
            else:
                if unique_index in existing:
                    cur.execute(f"ALTER TABLE `{table}` DROP INDEX `{unique_index}`")
                    print(f"  - {table} 重建唯一键 {unique_index}")
                cur.execute(
                    f"ALTER TABLE `{table}` ADD UNIQUE KEY `{unique_index}` ({unique_columns_sql})"
                )
                print(f"  + {table} 新增唯一键 {unique_index} ({unique_columns_sql})")

        if legacy_index and has_credit:
            ensure_index(cur, table, legacy_index, legacy_columns_sql, legacy_expected)
        if subject_index:
            ensure_index(cur, table, subject_index, subject_columns_sql, subject_expected)

        if not nullable:
            nulls = 0
            cur.execute(f"SELECT COUNT(*) AS c FROM `{table}` WHERE `subject_key` IS NULL")
            nulls = int(cur.fetchone()["c"] or 0)
            if nulls:
                raise RuntimeError(f"{table} 仍有 {nulls} 行 subject_key 为空，不能收紧 NOT NULL")
            cur.execute(
                f"ALTER TABLE `{table}` MODIFY COLUMN `subject_key` VARCHAR(36) NOT NULL "
                "COMMENT '主体业务键（UUID v4）'"
            )
        else:
            cur.execute(
                f"ALTER TABLE `{table}` MODIFY COLUMN `subject_key` VARCHAR(36) DEFAULT NULL "
                "COMMENT '主体业务键（UUID v4）；未匹配时为空'"
            )
        log_done(cur, log_id, {"table": table})
    except Exception as exc:
        log_failed(cur, log_id, str(exc))
        raise


def _scalar(cur, sql: str) -> int:
    cur.execute(sql)
    return int(list(cur.fetchone().values())[0] or 0)


def _sample_rows(cur, table: str, where_sql: str, limit: int = 3) -> list[dict]:
    """取异常分类的样例行，便于人工核对，不参与判定。"""
    cols = columns(cur, table)
    ref = "`record_id`" if "record_id" in cols else ("`id`" if "id" in cols else None)
    selects = []
    if ref:
        selects.append(f"t.{ref} AS `ref`")
    if "credit_code" in cols:
        selects.append("t.`credit_code`")
    selects.append("t.`subject_key`")
    if "credit_code" in cols and table_exists(cur, "customer_profile"):
        selects.append("p.`subject_key` AS `profile_subject_key`")
        sql = (
            f"SELECT {', '.join(selects)} FROM `{table}` t "
            "LEFT JOIN `customer_profile` p ON p.`credit_code` = t.`credit_code` "
            f"WHERE {where_sql} LIMIT {int(limit)}"
        )
    else:
        sql = f"SELECT {', '.join(selects)} FROM `{table}` t WHERE {where_sql} LIMIT {int(limit)}"
    cur.execute(sql)
    return list(cur.fetchall())


def audit(cur, tables: tuple[str, ...]) -> dict:
    """按“是否应关联 / 是否已正确关联”分类审计，异常不混入正常未关联。

    分类口径（互斥且并集等于总行数）：
        linked             已正确关联：有信用代码、有档案、subject_key 为 36 位且一致
        unlinked_normal    正常未关联：没有任何主体线索（信用代码与 subject_key 均为空）
        subject_only       仅 subject_key：新代码写入、无历史信用代码（信息项，不算异常）
        missing_profile    异常：有信用代码但找不到企业档案
        pending_backfill   异常：有信用代码且有档案，但 subject_key 未回填
        mismatch           异常：subject_key 与档案映射不一致
        bad_length         异常：subject_key 非空但长度不是 36
    """
    result: dict = {"tables": {}}
    for table in tables:
        cols = columns(cur, table)
        # 没有企业档案表时无法按外部标识核对，降级为只做结构检查。
        has_credit = "credit_code" in cols and table_exists(cur, "customer_profile")
        rows = _scalar(cur, f"SELECT COUNT(*) FROM `{table}`")
        subject_non_null = _scalar(
            cur,
            f"SELECT COUNT(*) FROM `{table}` "
            "WHERE `subject_key` IS NOT NULL AND `subject_key` <> ''",
        )
        distinct = _scalar(
            cur,
            f"SELECT COUNT(DISTINCT `subject_key`) FROM `{table}` "
            "WHERE `subject_key` IS NOT NULL AND `subject_key` <> ''",
        )

        bad_length_where = (
            "t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' "
            "AND CHAR_LENGTH(t.`subject_key`) <> 36"
        )

        if has_credit:
            base = (
                f"FROM `{table}` t "
                "LEFT JOIN `customer_profile` p ON p.`credit_code` = t.`credit_code`"
            )
            credit = "t.`credit_code` IS NOT NULL AND t.`credit_code` <> ''"
            bad_length = _scalar(
                cur, f"SELECT COUNT(*) {base} WHERE {bad_length_where}"
            )
            missing_profile_where = (
                f"{credit} AND p.`id` IS NULL AND NOT ({bad_length_where})"
            )
            missing_profile = _scalar(
                cur, f"SELECT COUNT(*) {base} WHERE {missing_profile_where}"
            )
            pending_where = (
                f"{credit} AND p.`id` IS NOT NULL "
                "AND (t.`subject_key` IS NULL OR t.`subject_key` = '')"
            )
            pending = _scalar(cur, f"SELECT COUNT(*) {base} WHERE {pending_where}")
            mismatch_where = (
                f"{credit} AND p.`id` IS NOT NULL "
                "AND t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' "
                "AND CHAR_LENGTH(t.`subject_key`) = 36 "
                "AND t.`subject_key` <> p.`subject_key`"
            )
            mismatch = _scalar(cur, f"SELECT COUNT(*) {base} WHERE {mismatch_where}")
            linked_where = (
                f"{credit} AND p.`id` IS NOT NULL "
                "AND t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' "
                "AND CHAR_LENGTH(t.`subject_key`) = 36 "
                "AND t.`subject_key` = p.`subject_key`"
            )
            linked = _scalar(cur, f"SELECT COUNT(*) {base} WHERE {linked_where}")
            unlinked_where = (
                "NOT (" + credit + ") "
                "AND (t.`subject_key` IS NULL OR t.`subject_key` = '')"
            )
            unlinked = _scalar(cur, f"SELECT COUNT(*) {base} WHERE {unlinked_where}")
            subject_only_where = (
                "NOT (" + credit + ") "
                "AND t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' "
                "AND CHAR_LENGTH(t.`subject_key`) = 36"
            )
            subject_only = _scalar(
                cur, f"SELECT COUNT(*) {base} WHERE {subject_only_where}"
            )
            samples = {
                "missing_profile": _sample_rows(cur, table, missing_profile_where),
                "pending_backfill": _sample_rows(cur, table, pending_where),
                "mismatch": _sample_rows(cur, table, mismatch_where),
                "bad_length": _sample_rows(cur, table, bad_length_where),
            }
        else:
            # 新装库没有历史 credit_code 列，无法按外部标识核对，只做结构检查。
            bad_length = _scalar(
                cur, f"SELECT COUNT(*) FROM `{table}` t WHERE {bad_length_where}"
            )
            linked = 0
            mismatch = 0
            missing_profile = 0
            pending = 0
            unlinked = _scalar(
                cur,
                f"SELECT COUNT(*) FROM `{table}` t "
                "WHERE t.`subject_key` IS NULL OR t.`subject_key` = ''",
            )
            subject_only = _scalar(
                cur,
                f"SELECT COUNT(*) FROM `{table}` t "
                "WHERE t.`subject_key` IS NOT NULL AND t.`subject_key` <> '' "
                "AND CHAR_LENGTH(t.`subject_key`) = 36",
            )
            samples = {
                "missing_profile": [],
                "pending_backfill": [],
                "mismatch": [],
                "bad_length": _sample_rows(cur, table, bad_length_where),
            }

        classified = (
            linked
            + unlinked
            + subject_only
            + missing_profile
            + pending
            + mismatch
            + bad_length
        )
        result["tables"][table] = {
            "rows": rows,
            "has_credit_column": has_credit,
            "linked": linked,
            "unlinked_normal": unlinked,
            "subject_only": subject_only,
            "missing_profile": missing_profile,
            "pending_backfill": pending,
            "mismatch": mismatch,
            "bad_length": bad_length,
            "classified": classified,
            "unclassified": rows - classified,
            "subject_key_non_null": subject_non_null,
            "subject_key_distinct": distinct,
            "samples": samples,
        }
    return result
