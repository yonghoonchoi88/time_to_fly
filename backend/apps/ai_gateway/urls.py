"""Routes under /api/ai/."""
from django.urls import path

from . import views

urlpatterns = [
    path("model/", views.model_view, name="ai-model"),
]
