from django.urls import path

from apps.lang.views import studio


urlpatterns = [
    path("studio/", studio, name="studio"),
]
