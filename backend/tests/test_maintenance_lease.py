from datetime import timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import MaintenanceLease
from app.services.governance_service import acquire_maintenance_lease, release_maintenance_lease, utc_now


def test_maintenance_lease_has_single_holder_until_expiry():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as first, Session(engine) as second:
        assert acquire_maintenance_lease(first, name="maintenance", holder_id="worker-a") is True
        assert acquire_maintenance_lease(second, name="maintenance", holder_id="worker-b") is False
        lease = first.get(MaintenanceLease, "maintenance")
        lease.expires_at = utc_now() - timedelta(seconds=1)
        first.commit()
        assert acquire_maintenance_lease(second, name="maintenance", holder_id="worker-b") is True
        second.expire_all()
        assert second.get(MaintenanceLease, "maintenance").holder_id == "worker-b"
        release_maintenance_lease(second, name="maintenance", holder_id="worker-a")
        assert second.get(MaintenanceLease, "maintenance") is not None
        release_maintenance_lease(second, name="maintenance", holder_id="worker-b")
        assert second.get(MaintenanceLease, "maintenance") is None
