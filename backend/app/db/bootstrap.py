"""应用启动时初始化数据库表（开发环境；生产建议用 docker init SQL）。"""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import text, update

from app.db.base import Base
from app.db import models  # noqa: F401 — 注册 ORM 映射
from app.db.migrations import run_startup_migrations
from app.db.session import engine

logger = logging.getLogger(__name__)


def init_database() -> None:
    try:
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables ensured (create_all).")
        # 历史版本可能已产生同项目多个活动任务。只保留最新一条，先把其余
        # 任务收敛为失败，确保后续部分唯一索引可以安全创建。
        with engine.begin() as connection:
            connection.execute(text("""
                UPDATE change_analysis_jobs
                SET status = 'failed', stage = '重复任务已收敛',
                    error_message = '同一项目存在更新的活动任务，本任务已停止，可按需重试。',
                    completed_at = CURRENT_TIMESTAMP
                WHERE id IN (
                    SELECT id FROM (
                        SELECT id, ROW_NUMBER() OVER (
                            PARTITION BY project_id ORDER BY created_at DESC, id DESC
                        ) AS active_rank
                        FROM change_analysis_jobs
                        WHERE status IN ('queued', 'running', 'cancelling')
                    ) ranked WHERE active_rank > 1
                )
            """))
            # 多 worker/滚动发布时，某个进程启动不代表其他进程中的任务已死。
            # 仅把二十四小时没有任何阶段更新的活动任务视为失联；健康检查会同步
            # 暴露这些任务。源文件保留，用户仍可重试。
            stale_before = datetime.now(timezone.utc) - timedelta(hours=24)
            connection.execute(
                update(models.ChangeAnalysisJob)
                .where(
                    models.ChangeAnalysisJob.status.in_({"queued", "running", "cancelling"}),
                    models.ChangeAnalysisJob.updated_at < stale_before,
                )
                .values(
                    status="failed",
                    stage="任务失联",
                    error_message="任务超过二十四小时没有进度更新，已安全停止，请重试或重新提交影像。",
                    completed_at=datetime.now(timezone.utc),
                )
            )
        # 先收敛重复活动任务，再为旧数据库创建部分唯一索引；否则历史重复
        # 数据会使索引迁移失败并跳过后续启动修复。
        run_startup_migrations(engine)
    except Exception as exc:
        logger.exception("Database initialization or startup migration failed")
        raise RuntimeError("数据库初始化失败，服务未启动以避免在不完整结构上运行") from exc
