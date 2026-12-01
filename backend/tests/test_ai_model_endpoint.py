"""GET /api/ai/model/ (contract v0.2, 6.6). The inference server is faked with ``responses``."""
import pytest
import requests
import responses

from apps.inspection.models import ModelVersion

pytestmark = pytest.mark.django_db

BASE_URL = "http://ai.test"
MODEL_URL = f"{BASE_URL}/model"
URL = "/api/ai/model/"

SERVED_MOCK = {
    "name": "kimchi-yolo",
    "engine": "mock",
    "version": "mock-0",
    "weights_sha256": None,
    "imgsz": 1280,
    "min_conf": 0.1,
    "class_names": ["foreign_object"],
}


@pytest.fixture(autouse=True)
def ai_base_url(settings):
    settings.FASTAPI_BASE_URL = BASE_URL


@pytest.fixture
def inspector_client(api_client, make_user):
    api_client.force_authenticate(make_user(username="inspector1", roles=["inspector"]))
    return api_client


@responses.activate
def test_reports_served_model_active_version_and_match(inspector_client):
    responses.get(MODEL_URL, json=SERVED_MOCK)

    res = inspector_client.get(URL)

    assert res.status_code == 200
    body = res.json()
    assert body["served"] == SERVED_MOCK
    assert body["active_version"] == {
        "name": "mock-0",
        "engine": "mock",
        "auto_ng_conf": 0.7,
        "review_conf": 0.25,
        "audit_rate": 0.05,
    }
    assert body["match"] is True


@responses.activate
@pytest.mark.parametrize(
    "served",
    [
        {**SERVED_MOCK, "version": "kimchi-exp001"},  # server switched, Django not yet
        {**SERVED_MOCK, "engine": "yolo"},  # same name, different engine
    ],
)
def test_mismatch_when_server_and_active_version_differ(inspector_client, served):
    responses.get(MODEL_URL, json=served)

    body = inspector_client.get(URL).json()

    assert body["active_version"]["name"] == "mock-0"
    assert body["match"] is False


@responses.activate
def test_no_active_version(inspector_client):
    ModelVersion.objects.update(is_active=False)
    responses.get(MODEL_URL, json=SERVED_MOCK)

    body = inspector_client.get(URL).json()

    assert body["active_version"] is None
    assert body["match"] is False


@responses.activate
@pytest.mark.parametrize(
    "fake",
    [
        {"body": requests.ConnectionError("connection refused")},
        {"status": 503, "json": {"detail": "engine not loaded"}},
        {"body": "not json", "status": 200},
    ],
    ids=["unreachable", "server-error", "bad-body"],
)
def test_inference_server_failure_is_502(inspector_client, fake):
    responses.get(MODEL_URL, **fake)

    res = inspector_client.get(URL)

    assert res.status_code == 502
    assert res.json()["detail"].startswith("AI server unreachable")


def test_requires_login(api_client):
    assert api_client.get(URL).status_code == 401


def test_requires_inspector_role(api_client, make_user):
    api_client.force_authenticate(make_user(username="no-role"))

    assert api_client.get(URL).status_code == 403
