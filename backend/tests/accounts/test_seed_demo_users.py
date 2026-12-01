import pytest
from django.contrib.auth.models import Group
from django.core.management import CommandError, call_command

from apps.accounts.permissions import highest_role

pytestmark = pytest.mark.django_db

PASSWORD = "pw-demo-test-123"
EXPECTED_ROLES = {
    "line-replay": "inspector",
    "inspector1": "inspector",
    "lead1": "shift_lead",
    "qa1": "qa_admin",
}


@pytest.fixture
def demo_password(monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)


def demo_users(django_user_model):
    return {u.username: u for u in django_user_model.objects.filter(username__in=EXPECTED_ROLES)}


def test_creates_demo_accounts_with_roles(demo_password, django_user_model):
    call_command("seed_demo_users")

    users = demo_users(django_user_model)
    assert {name: highest_role(u) for name, u in users.items()} == EXPECTED_ROLES
    assert all(u.check_password(PASSWORD) for u in users.values())
    assert users["qa1"].is_staff and users["qa1"].is_superuser
    assert not any(users[name].is_staff for name in ("line-replay", "inspector1", "lead1"))


def test_rerun_keeps_one_account_each_and_restores_roles(demo_password, django_user_model):
    call_command("seed_demo_users")
    lead = django_user_model.objects.get(username="lead1")
    lead.groups.set(Group.objects.filter(name="qa_admin"))

    call_command("seed_demo_users")

    assert django_user_model.objects.filter(username__in=EXPECTED_ROLES).count() == 4
    assert [g.name for g in django_user_model.objects.get(username="lead1").groups.all()] == ["shift_lead"]


def test_existing_password_kept_unless_reset(demo_password, django_user_model, monkeypatch):
    call_command("seed_demo_users")
    monkeypatch.setenv("DEMO_PASSWORD", "pw-demo-changed-456")

    call_command("seed_demo_users")
    assert django_user_model.objects.get(username="inspector1").check_password(PASSWORD)

    call_command("seed_demo_users", "--reset-passwords")
    assert django_user_model.objects.get(username="inspector1").check_password("pw-demo-changed-456")


def test_requires_password(monkeypatch, django_user_model):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)

    with pytest.raises(CommandError, match="DEMO_PASSWORD"):
        call_command("seed_demo_users")
    assert not demo_users(django_user_model)


def test_requires_role_groups(demo_password, django_user_model):
    Group.objects.filter(name="shift_lead").delete()

    with pytest.raises(CommandError, match="shift_lead"):
        call_command("seed_demo_users")
    assert not demo_users(django_user_model)
