"""GET /api/dashboard/recurrence/ (contract v0.2, 6.7)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.inspection.enums import DefectOrigin, DefectStatus
from apps.inspection.models import Defect, Inspection

pytestmark = pytest.mark.django_db

URL = "/api/dashboard/recurrence/"


def add_defect(inspection, defect_type, status=DefectStatus.CONFIRMED):
    Defect.objects.create(
        inspection=inspection, defect_type=defect_type, origin=DefectOrigin.HUMAN, status=status
    )


def test_counts_confirmed_defects_per_lot_and_type(dashboard_client, inspected):
    s01 = inspected(0.9, 0.8)  # two auto-confirmed foreign_object
    add_defect(s01, "leaf_paper")
    add_defect(s01, "insect", status=DefectStatus.REJECTED)  # rejected: not a defect
    inspected(0.5)  # REVIEW candidate, not confirmed yet
    s02 = inspected(0.9, lot_code="S02")
    add_defect(s02, "insect")

    res = dashboard_client.get(URL)

    assert res.status_code == 200
    assert res.json() == [
        {"lot_code": "S01", "defect_type": "foreign_object", "count": 2},
        {"lot_code": "S01", "defect_type": "leaf_paper", "count": 1},
        {"lot_code": "S02", "defect_type": "foreign_object", "count": 1},
        {"lot_code": "S02", "defect_type": "insect", "count": 1},
    ]


def test_window_uses_capture_time(dashboard_client, inspected):
    old = inspected(0.9)
    Inspection.objects.filter(pk=old.pk).update(captured_at=timezone.now() - timedelta(days=10))
    inspected(0.9, lot_code="S02")

    assert [r["lot_code"] for r in dashboard_client.get(URL).json()] == ["S02"]  # default 7 days
    assert len(dashboard_client.get(URL, {"days": 30}).json()) == 2


@pytest.mark.parametrize("days", ["0", "91", "abc", "-1"])
def test_bad_days_is_400(dashboard_client, days):
    res = dashboard_client.get(URL, {"days": days})

    assert res.status_code == 400
    assert "days" in res.json()


def test_requires_login(api_client):
    assert api_client.get(URL).status_code == 401
