"""轻量数据库迁移工具。

当前项目主要通过 SQLAlchemy `create_all` 初始化表结构，但 `create_all`
不会为已存在表自动补列，因此这里补充最小化迁移能力，用于在开发/演示环境
下自动修复历史库缺少的新字段。

当前内置迁移：
- detection_records.mask_image_key
- detection_records.original_image_key
- detection_records.result_image_key
- detection_records.analysis_profile
- 治理案件、通知、规则、工单与项目审计的组合查询索引
"""

from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


def _get_existing_columns(engine: Engine, table_name: str) -> set[str]:
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    if table_name not in table_names:
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _add_column_if_missing(
    engine: Engine,
    table_name: str,
    column_name: str,
    sql_type: str = "VARCHAR(500)",
) -> bool:
    columns = _get_existing_columns(engine, table_name)
    if not columns:
        logger.info("Skip migration for table %s: table not found.", table_name)
        return False
    if column_name in columns:
        return False

    sql = text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {sql_type}")
    with engine.begin() as conn:
        conn.execute(sql)

    logger.info("Added column %s.%s", table_name, column_name)
    return True


def _add_index_if_missing(
    engine: Engine, table_name: str, index_name: str, columns: tuple[str, ...],
) -> bool:
    inspector = inspect(engine)
    if table_name not in set(inspector.get_table_names()):
        return False
    existing_columns = _get_existing_columns(engine, table_name)
    if not set(columns).issubset(existing_columns):
        return False
    existing_indexes = {item["name"] for item in inspector.get_indexes(table_name)}
    if index_name in existing_indexes:
        return False
    # 表名、索引名与列名均来自下方代码常量，不接收外部输入。
    column_sql = ", ".join(columns)
    with engine.begin() as conn:
        conn.execute(text(f"CREATE INDEX {index_name} ON {table_name} ({column_sql})"))
    logger.info("Added index %s on %s", index_name, table_name)
    return True


def _add_active_analysis_job_constraint(engine: Engine) -> bool:
    """为历史库补上“每项目最多一个活动分析任务”的数据库约束。"""
    table_name = "change_analysis_jobs"
    index_name = "uq_change_analysis_jobs_active_project"
    inspector = inspect(engine)
    if table_name not in set(inspector.get_table_names()):
        return False
    if index_name in {item["name"] for item in inspector.get_indexes(table_name)}:
        return False
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE UNIQUE INDEX uq_change_analysis_jobs_active_project "
            "ON change_analysis_jobs (project_id) "
            "WHERE status IN ('queued', 'running', 'cancelling')"
        ))
    logger.info("Added partial unique index %s on %s", index_name, table_name)
    return True


def _add_case_source_ref_constraint(engine: Engine) -> bool:
    """Guarantee one case per stable external source inside a project."""
    table_name = "governance_cases"
    index_name = "uq_governance_cases_project_source_ref"
    inspector = inspect(engine)
    if table_name not in set(inspector.get_table_names()):
        return False
    if index_name in {item["name"] for item in inspector.get_indexes(table_name)}:
        return False
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE governance_cases SET source_ref = "
            "SUBSTR(source_ref, 1, 60) || :duplicate_marker || CAST(id AS VARCHAR) "
            "WHERE id IN ("
            "SELECT id FROM (SELECT id, ROW_NUMBER() OVER ("
            "PARTITION BY project_id, source_ref ORDER BY created_at, id"
            ") AS source_rank FROM governance_cases WHERE source_ref IS NOT NULL) ranked "
            "WHERE source_rank > 1)"
        ), {"duplicate_marker": ":legacy-duplicate:"})
        conn.execute(text(
            "CREATE UNIQUE INDEX uq_governance_cases_project_source_ref "
            "ON governance_cases (project_id, source_ref) WHERE source_ref IS NOT NULL"
        ))
    logger.info("Added partial unique index %s on %s", index_name, table_name)
    return True


def migrate_detection_record_storage_columns(engine: Engine) -> list[str]:
    changed: list[str] = []

    if _add_column_if_missing(engine, "detection_records", "original_image_key"):
        changed.append("detection_records.original_image_key")
    if _add_column_if_missing(engine, "detection_records", "result_image_key"):
        changed.append("detection_records.result_image_key")
    if _add_column_if_missing(engine, "detection_records", "mask_image_key"):
        changed.append("detection_records.mask_image_key")
    if _add_column_if_missing(engine, "detection_records", "analysis_profile", "JSON"):
        changed.append("detection_records.analysis_profile")

    return changed


def run_startup_migrations(engine: Engine) -> list[str]:
    """运行项目启动阶段允许自动执行的轻量迁移。"""
    changes: list[str] = []
    changes.extend(migrate_detection_record_storage_columns(engine))
    review_columns = {
        "review_status": "VARCHAR(20)",
        "review_comment": "TEXT",
        "reviewed_by_name": "VARCHAR(100)",
        "reviewed_at": "TIMESTAMP",
    }
    for column, sql_type in review_columns.items():
        if _add_column_if_missing(engine, "change_analyses", column, sql_type):
            changes.append(f"change_analyses.{column}")
    evidence_columns = {
        "visual_change_url": "VARCHAR(500)",
        "detailed_change_matrix": "JSON",
    }
    for column, sql_type in evidence_columns.items():
        if _add_column_if_missing(engine, "change_analyses", column, sql_type):
            changes.append(f"change_analyses.{column}")
    governance_indexes = (
        ("audit_projects", "ix_audit_projects_owner_updated", ("owner_id", "updated_at")),
        ("policy_rules", "ix_policy_rules_project_enabled", ("project_id", "enabled")),
        ("governance_cases", "ix_governance_cases_project_status_due", ("project_id", "status", "due_at")),
        ("governance_cases", "ix_governance_cases_project_rule", ("project_id", "rule_id")),
        ("governance_cases", "ix_governance_cases_project_asset_created", ("project_id", "asset_id", "created_at")),
        ("field_work_orders", "ix_field_work_orders_status_schedule", ("status", "scheduled_at")),
        ("monitoring_plans", "ix_monitoring_plans_project_enabled_due", ("project_id", "enabled", "next_run_at")),
        ("regulatory_documents", "ix_regulatory_documents_asset_expires", ("asset_id", "expires_date")),
        ("governance_notifications", "ix_governance_notifications_inbox", ("user_id", "is_read", "created_at")),
        ("project_audit_events", "ix_project_audit_events_project_created", ("project_id", "created_at")),
        ("change_analysis_jobs", "ix_change_analysis_jobs_project_created", ("project_id", "created_at")),
        ("change_analysis_jobs", "ix_change_analysis_jobs_status_updated", ("status", "updated_at")),
        ("remediation_programs", "ix_remediation_programs_project_status_due", ("project_id", "status", "due_at")),
        ("program_milestones", "ix_program_milestones_program_order", ("program_id", "sort_order")),
        ("program_milestones", "ix_program_milestones_status_due", ("status", "due_at")),
        ("program_finance_entries", "ix_program_finance_program_occurred", ("program_id", "occurred_at")),
        ("stakeholder_reports", "ix_stakeholder_reports_project_status_due", ("project_id", "status", "due_at")),
        ("stakeholder_reports", "ix_stakeholder_reports_project_fingerprint", ("project_id", "contact_fingerprint", "submitted_at")),
    )
    for table_name, index_name, columns in governance_indexes:
        if _add_index_if_missing(engine, table_name, index_name, columns):
            changes.append(index_name)
    if _add_active_analysis_job_constraint(engine):
        changes.append("uq_change_analysis_jobs_active_project")
    if _add_case_source_ref_constraint(engine):
        changes.append("uq_governance_cases_project_source_ref")
    if changes:
        logger.info("Startup migrations applied: %s", ", ".join(changes))
    else:
        logger.info("No startup migrations required.")
    return changes
