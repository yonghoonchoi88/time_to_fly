"""Aggregations behind /api/dashboard/ (contract v0.2, section 6.7).

Two kinds of numbers are mixed on purpose and documented per field in the contract:
- "since" figures count what happened after ``since`` (inspections received, tasks
  decided, actions closed);
- "current" figures are the state right now (pending reviews, open actions, lot status),
  because a backlog that started yesterday is still today's backlog.

Missing data is reported as None with n = 0, never as 0, so the screen can show "-"
instead of a misleading zero latency.
"""
import math
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.db.models import Count, DurationField, ExpressionWrapper, F
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError

from apps.inspection.enums import (
    ActionStatus,
    DefectStatus,
    InspectionStatus,
    LotStatus,
    ReviewDecision,
    ReviewReason,
    ReviewStatus,
    Verdict,
)
from apps.inspection.models import Action, Defect, Inspection, Lot, ReviewTask

KST = ZoneInfo("Asia/Seoul")
MAX_RECURRENCE_DAYS = 90
DEFAULT_RECURRENCE_DAYS = 7


# --- request parsing -----------------------------------------------------------------


def start_of_today_kst() -> datetime:
    """Midnight of the current day on the floor (KST), as an aware datetime."""
    return timezone.now().astimezone(KST).replace(hour=0, minute=0, second=0, microsecond=0)


def parse_since(raw: str | None) -> datetime:
    """Parse the ``since`` query value; default is today 00:00 KST. Naive values are UTC."""
    if not raw:
        return start_of_today_kst()
    value = raw.strip()
    # An unencoded "+09:00" arrives as " 09:00" because "+" means space in a query string.
    if "T" in value and " " in value:
        value = value.replace(" ", "+")
    try:
        parsed = parse_datetime(value)
    except ValueError:  # well-formed but impossible, e.g. month 13
        parsed = None
    if parsed is None:
        raise ValidationError({"since": ["not an ISO 8601 datetime, e.g. 2026-11-26T00:00:00Z"]})
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, dt_timezone.utc)
    return parsed


def parse_days(raw: str | None) -> int:
    if raw in (None, ""):
        return DEFAULT_RECURRENCE_DAYS
    try:
        days = int(raw)
    except ValueError:
        days = 0
    if not 1 <= days <= MAX_RECURRENCE_DAYS:
        raise ValidationError({"days": [f"must be an integer from 1 to {MAX_RECURRENCE_DAYS}"]})
    return days


# --- statistics ------------------------------------------------------------------------


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile; None when there is no data (shown as '-' on screen)."""
    if not values:
        return None
    ordered = sorted(values)
    return round(float(ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]), 1)


def _span_seconds(qs, start: str, end: str) -> list[float]:
    """``end - start`` in seconds for every row, computed by the database."""
    span = ExpressionWrapper(F(end) - F(start), output_field=DurationField())
    return [d.total_seconds() for d in qs.annotate(span=span).values_list("span", flat=True) if d is not None]


def _count_by(qs, field: str, keys) -> dict[str, int]:
    """Row counts per value of ``field``, with every expected key present (0 if absent)."""
    counts = dict.fromkeys(keys, 0)
    for value, n in qs.order_by().values_list(field).annotate(n=Count("id")):
        if value in counts:
            counts[value] = n
    return counts


# --- endpoints -------------------------------------------------------------------------


def summary(since: datetime) -> dict:
    inspections = Inspection.objects.filter(received_at__gte=since)
    status_counts = _count_by(inspections, "status", InspectionStatus.values)

    done = inspections.filter(status=InspectionStatus.DONE)
    engine_ms = [v for v in done.values_list("engine_latency_ms", flat=True) if v is not None]
    e2e_ms = [s * 1000 for s in _span_seconds(done.exclude(completed_at=None), "received_at", "completed_at")]

    decided = ReviewTask.objects.filter(status=ReviewStatus.DONE, decided_at__gte=since)

    current_actions = Action.objects.filter(status__in=[ActionStatus.OPEN, ActionStatus.IN_PROGRESS])
    closed_actions = Action.objects.filter(
        status__in=[ActionStatus.DONE, ActionStatus.CANCELLED], closed_at__gte=since
    )
    to_done_s = _span_seconds(
        Action.objects.filter(status=ActionStatus.DONE, defect__isnull=False, closed_at__gte=since),
        "defect__inspection__captured_at",
        "closed_at",
    )

    return {
        "since": since.astimezone(dt_timezone.utc),
        "inspections": {"total": sum(status_counts.values()), **status_counts},
        "verdicts": _count_by(inspections.exclude(verdict=None), "verdict", Verdict.values),
        "review": {
            "pending": ReviewTask.objects.filter(status=ReviewStatus.PENDING).count(),
            "decided": decided.count(),
            "audit_sampled": ReviewTask.objects.filter(
                reason=ReviewReason.AUDIT_SAMPLE, created_at__gte=since
            ).count(),
            "by_decision": _count_by(decided, "decision", ReviewDecision.values),
            "missed_found_by_audit": decided.filter(
                reason=ReviewReason.AUDIT_SAMPLE, decision=ReviewDecision.ADD_MISSED
            ).count(),
        },
        "actions": {
            **_count_by(current_actions, "status", [ActionStatus.OPEN, ActionStatus.IN_PROGRESS]),
            **_count_by(closed_actions, "status", [ActionStatus.DONE, ActionStatus.CANCELLED]),
        },
        "lots": _count_by(Lot.objects.all(), "status", LotStatus.values),
        "latency_ms": {
            "engine_p50": percentile(engine_ms, 50),
            "engine_p95": percentile(engine_ms, 95),
            "e2e_p50": percentile(e2e_ms, 50),
            "e2e_p95": percentile(e2e_ms, 95),
            "n": len(e2e_ms),
        },
        "detection_to_done_s": {
            "p50": percentile(to_done_s, 50),
            "max": round(max(to_done_s), 1) if to_done_s else None,
            "n": len(to_done_s),
        },
    }


def recurrence(days: int) -> list[dict]:
    """Confirmed defects per (lot, defect type) for frames captured in the last ``days``."""
    rows = (
        Defect.objects.filter(
            status=DefectStatus.CONFIRMED,
            inspection__captured_at__gte=timezone.now() - timedelta(days=days),
        )
        .values("inspection__lot__code", "defect_type")
        .annotate(count=Count("id"))
        .order_by("-count", "inspection__lot__code", "defect_type")
    )
    return [{"lot_code": r["inspection__lot__code"], "defect_type": r["defect_type"], "count": r["count"]} for r in rows]
