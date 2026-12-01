"""GET /api/ai/model/: the model being served next to the version inspections are recorded against."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.permissions import IsInspector
from apps.inspection.models import ModelVersion

from . import services


@api_view(["GET"])
@permission_classes([IsInspector])
def model_view(request):
    """Report the served model, the active ModelVersion and whether they match.

    ``match`` uses the same (engine, version) comparison as the inspection worker, so a
    false value here means new inspections will fail with "model version mismatch".
    """
    try:
        served = services.model_info()
    except services.AiServerError as exc:
        return Response({"detail": f"AI server unreachable: {exc}"}, status=502)

    active = ModelVersion.objects.filter(is_active=True).first()
    active_out = None
    if active is not None:
        active_out = {
            "name": active.name,
            "engine": active.engine,
            "auto_ng_conf": active.auto_ng_conf,
            "review_conf": active.review_conf,
            "audit_rate": active.audit_rate,
        }
    match = active is not None and (served.get("engine"), served.get("version")) == (active.engine, active.name)
    return Response({"served": served, "active_version": active_out, "match": match})
