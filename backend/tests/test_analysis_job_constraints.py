from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import AuditProject, ChangeAnalysisJob, GovernanceCase, User


def _job(project_id):
    return ChangeAnalysisJob(
        project_id=project_id,
        before_date="2025-01-01",
        after_date="2025-02-01",
        before_filename="before.png",
        after_filename="after.png",
        before_image_key="uploads/before.png",
        after_image_key="uploads/after.png",
    )


def test_database_allows_only_one_active_analysis_job_per_project():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        owner = User(username="owner", email="owner@example.com", password_hash="x")
        project = AuditProject(owner=owner, name="项目")
        db.add(project)
        db.commit()

        first = _job(project.id)
        db.add(first)
        db.commit()
        db.add(_job(project.id))
        try:
            db.commit()
            accepted_duplicate = True
        except IntegrityError:
            accepted_duplicate = False
            db.rollback()
        assert accepted_duplicate is False

        first.status = "failed"
        db.commit()
        db.add(_job(project.id))
        db.commit()
        assert db.query(ChangeAnalysisJob).count() == 2


def test_database_allows_only_one_case_per_source_reference():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        owner = User(username="case-owner", email="case-owner@example.com", password_hash="x")
        project = AuditProject(owner=owner, name="项目")
        db.add(project)
        db.commit()

        def item(number):
            return GovernanceCase(
                project_id=project.id, case_no=number, title="案件", source="indicator",
                source_ref="indicator:1:observation:1", category="indicator", priority="medium",
                risk_score=50, reporter_name="系统",
            )

        db.add(item("LS-1"))
        db.commit()
        db.add(item("LS-2"))
        try:
            db.commit()
            accepted_duplicate = True
        except IntegrityError:
            accepted_duplicate = False
            db.rollback()
        assert accepted_duplicate is False
