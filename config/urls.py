"""
URL configuration for config project.
"""

from django.contrib import admin
from django.urls import path, re_path, include
from django.http import JsonResponse

def health_check(request):
    """
    Health check endpoint returning 200 JSON {"status": "ok"} with no authentication.
    """
    return JsonResponse({"status": "ok"})

urlpatterns = [
    path('admin/', admin.site.urls),
    re_path(r'^health/?$', health_check, name='health_check'),
    path('api/', include('warehouse.urls')),
]
