from django.urls import path
from . import views

urlpatterns = [
    path("health", views.health),
    path("import", views.import_reviews),
    path("export/labels.csv", views.export_labels),
    path("insights", views.insights_summary),
    path("reviews", views.theme_reviews),
    path("ask", views.ask_reviews),
]