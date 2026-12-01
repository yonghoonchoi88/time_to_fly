"""Dashboard aggregation endpoints (contract v0.2, section 6.7)."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.permissions import IsInspector

from . import queries


@api_view(["GET"])
@permission_classes([IsInspector])
def summary(request):
    """GET /api/dashboard/summary/?since=<ISO 8601>: operational counts and latencies."""
    since = queries.parse_since(request.query_params.get("since"))
    return Response(queries.summary(since))


@api_view(["GET"])
@permission_classes([IsInspector])
def recurrence(request):
    """GET /api/dashboard/recurrence/?days=7: confirmed defects per lot and defect type."""
    days = queries.parse_days(request.query_params.get("days"))
    return Response(queries.recurrence(days))
