"""Routes under /api/dashboard/."""
from django.urls import path

from . import api_views

urlpatterns = [
    path("summary/", api_views.summary, name="dashboard-summary"),
    path("recurrence/", api_views.recurrence, name="dashboard-recurrence"),
]
