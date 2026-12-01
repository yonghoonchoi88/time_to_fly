from django.apps import AppConfig


class DashboardConfig(AppConfig):
    """Read-only operational views over the inspection ontology.

    This app owns no models: every number is computed from apps.inspection tables, so it
    never adds migrations that could collide with the domain app.
    """

    name = "apps.dashboard"
    label = "dashboard"
