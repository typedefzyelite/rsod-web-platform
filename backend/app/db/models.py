import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base

# SQLite 与 PostgreSQL 通用的 JSON 列
JsonType = JSON().with_variant(JSONB, "postgresql")


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    nickname: Mapped[str | None] = mapped_column(String(50), nullable=True)
    role: Mapped[str] = mapped_column(String(20), default="user")
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    detection_records: Mapped[list["DetectionRecord"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    api_keys: Mapped[list["ApiKey"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    projects: Mapped[list["AuditProject"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )


class MaintenanceLease(Base):
    """跨进程周期任务租约，避免每个 API worker 重复执行同一维护批次。"""

    __tablename__ = "maintenance_leases"

    name: Mapped[str] = mapped_column(String(100), primary_key=True)
    holder_id: Mapped[str] = mapped_column(String(180), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DetectionRecord(Base):
    __tablename__ = "detection_records"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    type: Mapped[str] = mapped_column(String(20), default="single")
    status: Mapped[str] = mapped_column(String(20), default="completed")
    model_name: Mapped[str] = mapped_column(String(50), nullable=False)
    model_version: Mapped[str] = mapped_column(String(20), default="1.0.0")
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    total_objects: Mapped[int] = mapped_column(Integer, default=0)
    detection_time: Mapped[float | None] = mapped_column(Float, nullable=True)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result_image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mask_image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    original_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mask_image_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    class_stats: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    top_class_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    top_class_name_cn: Mapped[str | None] = mapped_column(String(100), nullable=True)
    top_class_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    analysis_profile: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped[User | None] = relationship(back_populates="detection_records")


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="api_keys")


class AuditProject(Base):
    """工程/园区/矿区变化审计项目。"""

    __tablename__ = "audit_projects"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    boundary_geojson: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    owner: Mapped[User] = relationship(back_populates="projects")
    analyses: Mapped[list["ChangeAnalysis"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    analysis_jobs: Mapped[list["ChangeAnalysisJob"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    land_assets: Mapped[list["LandAsset"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    governance_cases: Mapped[list["GovernanceCase"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    policy_rules: Mapped[list["PolicyRule"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    monitoring_plans: Mapped[list["MonitoringPlan"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    compliance_indicators: Mapped[list["ComplianceIndicator"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    members: Mapped[list["ProjectMember"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    audit_events: Mapped[list["ProjectAuditEvent"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    retention_policy: Mapped["ProjectRetentionPolicy | None"] = relationship(
        back_populates="project", cascade="all, delete-orphan", uselist=False
    )
    remediation_programs: Mapped[list["RemediationProgram"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    stakeholder_reports: Mapped[list["StakeholderReport"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", foreign_keys="StakeholderReport.project_id"
    )
    __table_args__ = (
        Index("ix_audit_projects_owner_updated", "owner_id", "updated_at"),
    )


class ChangeAnalysis(Base):
    """一次双时相土地变化审计及其可复核证据。"""

    __tablename__ = "change_analyses"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), default="completed")
    before_date: Mapped[str] = mapped_column(String(20), nullable=False)
    after_date: Mapped[str] = mapped_column(String(20), nullable=False)
    before_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    after_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    before_image_key: Mapped[str] = mapped_column(String(500), nullable=False)
    after_image_key: Mapped[str] = mapped_column(String(500), nullable=False)
    before_overlay_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    after_overlay_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    change_overlay_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    visual_change_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    spatial_metadata: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    change_matrix: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    detailed_change_matrix: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    patches: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    patch_geojson: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    summary: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    processing_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[str | None] = mapped_column(String(20), default="pending", nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="analyses")
    review_events: Mapped[list["AnalysisReviewEvent"]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )
    patch_corrections: Mapped[list["PatchCorrection"]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )


class AnalysisReviewEvent(Base):
    """不可覆盖的审计结论复核流水。"""

    __tablename__ = "analysis_review_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("change_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    analysis: Mapped[ChangeAnalysis] = relationship(back_populates="review_events")


class PatchCorrection(Base):
    """斑块人工纠错版本；每次保存均新增一条，原始判读永不覆盖。"""

    __tablename__ = "patch_corrections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("change_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    patch_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    original_values: Mapped[dict] = mapped_column(JsonType, nullable=False)
    corrected_values: Mapped[dict] = mapped_column(JsonType, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    analysis: Mapped[ChangeAnalysis] = relationship(back_populates="patch_corrections")
    __table_args__ = (UniqueConstraint("analysis_id", "patch_id", "version", name="uq_patch_correction_version"),)


class ChangeAnalysisJob(Base):
    """可恢复查询的双时相分析任务。"""

    __tablename__ = "change_analysis_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("change_analyses.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False, index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stage: Mapped[str] = mapped_column(String(100), default="等待处理", nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    before_date: Mapped[str] = mapped_column(String(20), nullable=False)
    after_date: Mapped[str] = mapped_column(String(20), nullable=False)
    before_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    after_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    before_image_key: Mapped[str] = mapped_column(String(500), nullable=False)
    after_image_key: Mapped[str] = mapped_column(String(500), nullable=False)
    pixel_size_m: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    min_patch_area_m2: Mapped[float] = mapped_column(Float, default=20.0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="analysis_jobs")
    analysis: Mapped[ChangeAnalysis | None] = relationship()
    __table_args__ = (
        Index("ix_change_analysis_jobs_project_created", "project_id", "created_at"),
        Index("ix_change_analysis_jobs_status_updated", "status", "updated_at"),
        # 多进程部署时，Python 进程内锁无法阻止两个 worker 同时为同一项目
        # 建任务。部分唯一索引把这个业务约束下沉到数据库。
        Index(
            "uq_change_analysis_jobs_active_project",
            "project_id",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running', 'cancelling')"),
            postgresql_where=text("status IN ('queued', 'running', 'cancelling')"),
        ),
    )


class LandAsset(Base):
    """项目内可持续管理的地块、设施或责任单元台账。"""

    __tablename__ = "land_assets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(40), default="parcel", nullable=False)
    current_use: Mapped[str | None] = mapped_column(String(80), nullable=True)
    planned_use: Mapped[str | None] = mapped_column(String(80), nullable=True)
    area_m2: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    geometry: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    owner_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    responsible_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    responsible_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    contract_start: Mapped[str | None] = mapped_column(String(20), nullable=True)
    contract_end: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="active", nullable=False, index=True)
    tags: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    attributes: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="land_assets")
    cases: Mapped[list["GovernanceCase"]] = relationship(back_populates="asset")
    regulatory_documents: Mapped[list["RegulatoryDocument"]] = relationship(
        back_populates="asset", cascade="all, delete-orphan"
    )
    __table_args__ = (UniqueConstraint("project_id", "code", name="uq_project_asset_code"),)


class PolicyRule(Base):
    """可解释、可启停、带版本的治理规则。"""

    __tablename__ = "policy_rules"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(50), default="compliance", nullable=False)
    conditions: Mapped[list] = mapped_column(JsonType, nullable=False, default=list)
    match_mode: Mapped[str] = mapped_column(String(10), default="all", nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    score: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    sla_hours: Mapped[int] = mapped_column(Integer, default=72, nullable=False)
    auto_create_case: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="policy_rules")
    __table_args__ = (
        Index("ix_policy_rules_project_enabled", "project_id", "enabled"),
    )


class GovernanceCase(Base):
    """从风险发现到整改归档的业务案件。"""

    __tablename__ = "governance_cases"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("land_assets.id", ondelete="SET NULL"), nullable=True, index=True
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("change_analyses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("policy_rules.id", ondelete="SET NULL"), nullable=True
    )
    case_no: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="manual", nullable=False, index=True)
    source_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    category: Mapped[str] = mapped_column(String(50), default="other", nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="medium", nullable=False, index=True)
    risk_score: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    risk_explanation: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="new", nullable=False, index=True)
    assignee_name: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    reporter_name: Mapped[str] = mapped_column(String(100), nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    location_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    geometry: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="governance_cases")
    asset: Mapped[LandAsset | None] = relationship(back_populates="cases")
    work_orders: Mapped[list["FieldWorkOrder"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    events: Mapped[list["CaseLedgerEvent"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    evidences: Mapped[list["CaseEvidence"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    program_links: Mapped[list["ProgramCaseLink"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    __table_args__ = (
        Index("ix_governance_cases_project_status_due", "project_id", "status", "due_at"),
        Index("ix_governance_cases_project_rule", "project_id", "rule_id"),
        Index("ix_governance_cases_project_asset_created", "project_id", "asset_id", "created_at"),
        Index(
            "uq_governance_cases_project_source_ref", "project_id", "source_ref", unique=True,
            sqlite_where=text("source_ref IS NOT NULL"),
            postgresql_where=text("source_ref IS NOT NULL"),
        ),
    )


class FieldWorkOrder(Base):
    """现场核查、整改复查等可执行工单。"""

    __tablename__ = "field_work_orders"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    order_no: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    order_type: Mapped[str] = mapped_column(String(30), default="inspection", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False, index=True)
    assignee_name: Mapped[str] = mapped_column(String(100), nullable=False)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checklist: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    findings: Mapped[str | None] = mapped_column(Text, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    case: Mapped[GovernanceCase] = relationship(back_populates="work_orders")
    __table_args__ = (
        Index("ix_field_work_orders_status_schedule", "status", "scheduled_at"),
    )


class CaseEvidence(Base):
    """案件证据索引；保存摘要、来源和内容哈希，文件可由统一存储托管。"""

    __tablename__ = "case_evidences"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    object_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    external_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    captured_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    case: Mapped[GovernanceCase] = relationship(back_populates="evidences")


class CaseLedgerEvent(Base):
    """哈希串联的案件追加式事件，用于校验业务记录是否被改写。"""

    __tablename__ = "case_ledger_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    payload: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    case: Mapped[GovernanceCase] = relationship(back_populates="events")
    __table_args__ = (UniqueConstraint("case_id", "sequence", name="uq_case_ledger_sequence"),)


class MonitoringPlan(Base):
    """独立于单次影像分析的周期监管计划。"""

    __tablename__ = "monitoring_plans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), default="manual_upload", nullable=False)
    cadence_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    thresholds: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    recipients: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    created_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="monitoring_plans")
    __table_args__ = (
        Index("ix_monitoring_plans_project_enabled_due", "project_id", "enabled", "next_run_at"),
    )


class ProjectRetentionPolicy(Base):
    """项目数据保留与法律保全策略；只做显式评估，不静默删除业务证据。"""

    __tablename__ = "project_retention_policies"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    evidence_retention_days: Mapped[int] = mapped_column(Integer, default=2555, nullable=False)
    source_imagery_retention_days: Mapped[int] = mapped_column(Integer, default=1095, nullable=False)
    closed_case_archive_days: Mapped[int] = mapped_column(Integer, default=180, nullable=False)
    retain_audit_log_forever: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    legal_hold: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    legal_hold_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="retention_policy")


class RemediationProgram(Base):
    """将零散案件组织为可核算、可验收的专项整改项目。"""

    __tablename__ = "remediation_programs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    program_type: Mapped[str] = mapped_column(String(50), default="remediation", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="planned", nullable=False, index=True)
    manager_name: Mapped[str] = mapped_column(String(100), nullable=False)
    budget_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    target_area_m2: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    project: Mapped[AuditProject] = relationship(back_populates="remediation_programs")
    case_links: Mapped[list["ProgramCaseLink"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    milestones: Mapped[list["ProgramMilestone"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    finance_entries: Mapped[list["ProgramFinanceEntry"]] = relationship(back_populates="program", cascade="all, delete-orphan")
    __table_args__ = (
        UniqueConstraint("project_id", "code", name="uq_project_remediation_program_code"),
        Index("ix_remediation_programs_project_status_due", "project_id", "status", "due_at"),
    )


class ProgramCaseLink(Base):
    __tablename__ = "program_case_links"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    program_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("remediation_programs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    linked_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    program: Mapped[RemediationProgram] = relationship(back_populates="case_links")
    case: Mapped[GovernanceCase] = relationship(back_populates="program_links")
    __table_args__ = (UniqueConstraint("program_id", "case_id", name="uq_program_case_link"),)


class ProgramMilestone(Base):
    __tablename__ = "program_milestones"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    program_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("remediation_programs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False, index=True)
    weight: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    program: Mapped[RemediationProgram] = relationship(back_populates="milestones")
    __table_args__ = (
        Index("ix_program_milestones_program_order", "program_id", "sort_order"),
        Index("ix_program_milestones_status_due", "status", "due_at"),
    )


class ProgramFinanceEntry(Base):
    """不可覆盖的专项资金流水；更正通过追加冲销记录完成。"""

    __tablename__ = "program_finance_entries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    program_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("remediation_programs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entry_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    vendor_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    reference_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    program: Mapped[RemediationProgram] = relationship(back_populates="finance_entries")
    __table_args__ = (Index("ix_program_finance_program_occurred", "program_id", "occurred_at"),)


class StakeholderReport(Base):
    """群众、企业和基层组织上报线索；联系方式只保存脱敏值与不可逆指纹。"""

    __tablename__ = "stakeholder_reports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_no: Mapped[str] = mapped_column(String(50), nullable=False, unique=True, index=True)
    channel: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    reporter_type: Mapped[str] = mapped_column(String(30), default="citizen", nullable=False)
    reporter_alias: Mapped[str | None] = mapped_column(String(100), nullable=True)
    contact_masked: Mapped[str | None] = mapped_column(String(120), nullable=True)
    contact_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    privacy_consent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(50), default="other", nullable=False)
    priority: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="received", nullable=False, index=True)
    location_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    geometry: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stakeholder_reports.id", ondelete="SET NULL"), nullable=True, index=True
    )
    converted_case_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("governance_cases.id", ondelete="SET NULL"), nullable=True, index=True
    )
    triage_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    created_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    project: Mapped[AuditProject] = relationship(back_populates="stakeholder_reports", foreign_keys=[project_id])
    duplicate_of: Mapped["StakeholderReport | None"] = relationship(remote_side=[id], foreign_keys=[duplicate_of_id])
    converted_case: Mapped["GovernanceCase | None"] = relationship(foreign_keys=[converted_case_id])
    __table_args__ = (
        Index("ix_stakeholder_reports_project_status_due", "project_id", "status", "due_at"),
        Index("ix_stakeholder_reports_project_fingerprint", "project_id", "contact_fingerprint", "submitted_at"),
    )


class GovernanceNotification(Base):
    """站内业务通知。"""

    __tablename__ = "governance_notifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    notification_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    severity: Mapped[str] = mapped_column(String(20), default="info", nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        Index("ix_governance_notifications_inbox", "user_id", "is_read", "created_at"),
    )


class ComplianceIndicator(Base):
    """耕地保护、建设规模、生态修复等可量化管控指标。"""

    __tablename__ = "compliance_indicators"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(50), default="land_control", nullable=False)
    unit: Mapped[str] = mapped_column(String(30), nullable=False)
    direction: Mapped[str] = mapped_column(String(20), default="max", nullable=False)
    target_value: Mapped[float] = mapped_column(Float, nullable=False)
    warning_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    period: Mapped[str | None] = mapped_column(String(40), nullable=True)
    responsible_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    auto_create_case: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="compliance_indicators")
    observations: Mapped[list["IndicatorObservation"]] = relationship(
        back_populates="indicator", cascade="all, delete-orphan"
    )
    __table_args__ = (UniqueConstraint("project_id", "code", name="uq_project_indicator_code"),)


class IndicatorObservation(Base):
    """指标观测历史，不覆盖过去的报送值。"""

    __tablename__ = "indicator_observations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    indicator_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("compliance_indicators.id", ondelete="CASCADE"), nullable=False, index=True
    )
    value: Mapped[float] = mapped_column(Float, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(50), default="manual", nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    indicator: Mapped[ComplianceIndicator] = relationship(back_populates="observations")


class RegulatoryDocument(Base):
    """关联地块的证照、合同、批文和到期预警台账。"""

    __tablename__ = "regulatory_documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("land_assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_type: Mapped[str] = mapped_column(String(50), nullable=False)
    document_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    issuer: Mapped[str | None] = mapped_column(String(160), nullable=True)
    issued_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    expires_date: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="valid", nullable=False, index=True)
    object_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    asset: Mapped[LandAsset] = relationship(back_populates="regulatory_documents")
    __table_args__ = (
        Index("ix_regulatory_documents_asset_expires", "asset_id", "expires_date"),
    )


class ProjectMember(Base):
    """项目协作成员及最小权限角色。"""

    __tablename__ = "project_members"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(30), default="viewer", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False, index=True)
    invited_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[AuditProject] = relationship(back_populates="members")
    user: Mapped[User] = relationship()
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member_user"),)


class ProjectAuditEvent(Base):
    """项目级不可覆盖操作日志，覆盖资产、规则、成员和监测计划。"""

    __tablename__ = "project_audit_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("audit_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    payload: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    project: Mapped[AuditProject] = relationship(back_populates="audit_events")
    __table_args__ = (
        Index("ix_project_audit_events_project_created", "project_id", "created_at"),
    )


# 平台占位表（与 01_platform_schema.sql 对齐，避免 create_all 冲突时单独使用）
class PlatformDataset(Base):
    __tablename__ = "datasets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
