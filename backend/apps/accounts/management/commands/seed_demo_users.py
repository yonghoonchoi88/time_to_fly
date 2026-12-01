"""``python manage.py seed_demo_users [--reset-passwords]``: create the demo accounts.

The accounts are used by the line replay tool, the E2E smoke test and the demo video.
All of them share the password in DEMO_PASSWORD, so no credential lands in the
repository. Re-running is safe: missing users are created, existing users keep their
password unless --reset-passwords is given, and roles and admin flags are re-applied
every time so the accounts always match the table below.
"""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

# username, role group, staff + superuser
DEMO_USERS = [
    ("line-replay", "inspector", False),
    ("inspector1", "inspector", False),
    ("lead1", "shift_lead", False),
    ("qa1", "qa_admin", True),
]


class Command(BaseCommand):
    help = "Create or update the demo accounts (password from DEMO_PASSWORD)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Also set DEMO_PASSWORD on accounts that already exist.",
        )

    def handle(self, *args, reset_passwords=False, **options):
        password = os.environ.get("DEMO_PASSWORD", "")
        if not password:
            raise CommandError("DEMO_PASSWORD is not set; add it to .env and recreate the containers")

        roles = {role for _, role, _ in DEMO_USERS}
        groups = {group.name: group for group in Group.objects.filter(name__in=roles)}
        missing = sorted(roles - groups.keys())
        if missing:
            raise CommandError(f"role groups missing: {', '.join(missing)}; run `manage.py migrate` first")

        User = get_user_model()
        with transaction.atomic():
            for username, role, admin in DEMO_USERS:
                user, created = User.objects.get_or_create(username=username)
                if created or reset_passwords:
                    user.set_password(password)
                user.is_staff = user.is_superuser = admin
                user.save()
                user.groups.set([groups[role]])
                self.stdout.write(f"{'created' if created else 'updated'} {username} ({role})")
        self.stdout.write(self.style.SUCCESS(f"{len(DEMO_USERS)} demo accounts ready"))
