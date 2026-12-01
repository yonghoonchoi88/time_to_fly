import pytest
from rest_framework.test import APIClient

from apps.inspection.models import ModelVersion


@pytest.fixture(autouse=True)
def no_random_audit(db):
    """Audit sampling is random per inspection; switch it off so counts are exact.

    Tests that need an audit task raise the rate themselves.
    """
    ModelVersion.objects.filter(is_active=True).update(audit_rate=0.0)


@pytest.fixture
def dashboard_client(make_user):
    client = APIClient()
    client.force_authenticate(make_user(username="inspector1", roles=["inspector"]))
    return client
