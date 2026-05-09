from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.lang.studio_service import LangStudioService


@login_required
def studio(request):
    context = LangStudioService().dashboard_context()
    return render(request, "lang/studio.html", context)
