"""GET /api/dashboard/summary/ (contract v0.2, 6.7)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.dashboard.queries import parse_since, percentile, start_of_today_kst
from apps.inspection.enums import ActionStatus, ActionType, DefectStatus, ReviewDecision
from apps.inspection.models import Inspection, ModelVersion, ReviewTask
from apps.inspection.services import actions, review
from apps.inspection.services.inspections import fail_inspection

pytestmark = pytest.mark.django_db

URL = "/api/dashboard/summary/"


def get(client, **params):
    res = client.get(URL, params)
    assert res.status_code == 200, res.content
    return res.json()


def test_empty_database_reports_zeros_and_nulls(dashboard_client):
    body = get(dashboard_client)

    assert body["inspections"] == {"total": 0, "queued": 0, "done": 0, "failed": 0}
    assert body["verdicts"] == {"OK": 0, "NG": 0, "REVIEW": 0}
    assert body["review"] == {
        "pending": 0,
        "decided": 0,
        "audit_sampled": 0,
        "by_decision": {"confirm": 0, "reject": 0, "add_missed": 0},
        "missed_found_by_audit": 0,
    }
    assert body["actions"] == {"open": 0, "in_progress": 0, "done": 0, "cancelled": 0}
    assert body["latency_ms"] == {"engine_p50": None, "engine_p95": None, "e2e_p50": None, "e2e_p95": None, "n": 0}
    assert body["detection_to_done_s"] == {"p50": None, "max": None, "n": 0}


def test_default_since_is_today_midnight_kst_reported_in_utc(dashboard_client):
    body = get(dashboard_client)

    expected = start_of_today_kst().astimezone(timezone.get_fixed_timezone(0))
    assert body["since"] == expected.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert body["since"].endswith(":00:00Z")


def test_counts_inspections_verdicts_and_latency(dashboard_client, inspected, receive):
    inspected(0.9)  # NG
    inspected(0.5)  # REVIEW
    inspected(0.1)  # OK (candidate below review threshold)
    inspected(lot_code="S02")  # OK, no candidates
    receive()  # still queued
    fail_inspection(receive().pk, "AI server unavailable")

    body = get(dashboard_client)

    assert body["inspections"] == {"total": 6, "queued": 1, "done": 4, "failed": 1}
    assert body["verdicts"] == {"OK": 2, "NG": 1, "REVIEW": 1}
    assert body["review"]["pending"] == 1
    latency = body["latency_ms"]
    assert latency["n"] == 4
    assert latency["engine_p50"] == latency["engine_p95"] == 12.5  # make_prediction's latency_ms
    assert latency["e2e_p50"] is not None and 0 <= latency["e2e_p50"] <= latency["e2e_p95"]


def test_since_excludes_earlier_inspections(dashboard_client, inspected):
    old = inspected(0.9)
    Inspection.objects.filter(pk=old.pk).update(received_at=timezone.now() - timedelta(days=2))
    inspected(0.5)

    body = get(dashboard_client, since=(timezone.now() - timedelta(days=1)).isoformat())

    assert body["inspections"]["total"] == 1
    assert body["verdicts"] == {"OK": 0, "NG": 0, "REVIEW": 1}


def test_review_decisions_and_missed_found_by_audit(dashboard_client, inspected, reviewer):
    low = inspected(0.5)
    review.decide(low.review_tasks.get().pk, decision=ReviewDecision.CONFIRM, reviewer=reviewer)
    ModelVersion.objects.filter(is_active=True).update(audit_rate=1.0)
    audited = inspected()  # OK verdict, always audited now
    missed = review.MissedDefect("leaf_paper", (300.0, 210.0, 25.0, 25.0))
    review.decide(audited.review_tasks.get().pk, decision=ReviewDecision.ADD_MISSED, reviewer=reviewer, missed=missed)
    inspected()  # another audit sample, still pending

    body = get(dashboard_client)["review"]

    assert body == {
        "pending": 1,
        "decided": 2,
        "audit_sampled": 2,
        "by_decision": {"confirm": 1, "reject": 0, "add_missed": 1},
        "missed_found_by_audit": 1,
    }


def test_actions_lots_and_detection_to_done(dashboard_client, inspected):
    ng = inspected(0.9)
    Inspection.objects.filter(pk=ng.pk).update(captured_at=timezone.now() - timedelta(minutes=10))
    defect = ng.defects.get(status=DefectStatus.CONFIRMED)
    hold = actions.open_action(
        lot_code="S01", action_type=ActionType.HOLD_LOT, owner="park", actor="lead1", defect_id=defect.pk
    )
    for target in (ActionStatus.IN_PROGRESS, ActionStatus.DONE):
        actions.change_status(hold.pk, target=target, actor="park")
    actions.open_action(lot_code="S01", action_type=ActionType.RECHECK, owner="park", actor="lead1")
    stop = actions.open_action(lot_code="S01", action_type=ActionType.STOP_LINE, owner="park", actor="lead1")
    actions.change_status(stop.pk, target=ActionStatus.CANCELLED, actor="park")
    inspected(lot_code="S02")

    body = get(dashboard_client)

    assert body["actions"] == {"open": 1, "in_progress": 0, "done": 1, "cancelled": 1}
    assert body["lots"] == {"open": 1, "on_hold": 1, "released": 0, "scrapped": 0}
    to_done = body["detection_to_done_s"]
    assert to_done["n"] == 1  # the unlinked and cancelled actions carry no detection time
    assert 600 <= to_done["p50"] == to_done["max"] < 660


def test_bad_since_is_400(dashboard_client):
    res = dashboard_client.get(URL, {"since": "yesterday"})

    assert res.status_code == 400
    assert "since" in res.json()


def test_requires_login_and_role(api_client, make_user):
    assert api_client.get(URL).status_code == 401
    api_client.force_authenticate(make_user(username="no-role"))
    assert api_client.get(URL).status_code == 403


@pytest.mark.parametrize(
    "raw, expected_utc",
    [
        ("2026-11-26T00:00:00Z", "2026-11-26T00:00:00+00:00"),
        ("2026-11-26T00:00:00", "2026-11-26T00:00:00+00:00"),  # naive means UTC
        ("2026-11-26T09:00:00+09:00", "2026-11-26T00:00:00+00:00"),
        ("2026-11-26T09:00:00 09:00", "2026-11-26T00:00:00+00:00"),  # "+" decoded as a space
    ],
)
def test_parse_since(raw, expected_utc):
    assert parse_since(raw).astimezone(timezone.get_fixed_timezone(0)).isoformat() == expected_utc


def test_percentile_nearest_rank():
    values = [float(v) for v in range(1, 11)]
    assert percentile(values, 50) == 5.0
    assert percentile(values, 95) == 10.0
    assert percentile([7.26], 95) == 7.3  # rounded to 0.1
    assert percentile([], 50) is None
