from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.templatetags.static import static
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_safe

from .branding import APP_NAME


@require_safe
def manifest(request):
    root = reverse("dashboard")
    icons = [
        {"src": static("icons/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": static("icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": static("icons/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ]
    return JsonResponse({
        "id": root, "scope": root, "start_url": root,
        "name": APP_NAME, "short_name": APP_NAME, "description": "حسابداری تخصصی طلا",
        "lang": "fa", "dir": "rtl", "display": "standalone",
        "theme_color": "#142622", "background_color": "#f5f6f2", "icons": icons,
    }, content_type="application/manifest+json")


@require_safe
def service_worker(request):
    script = render_to_string("pwa_service_worker.js", {"app_name": APP_NAME, "start_url": reverse("dashboard")})
    return HttpResponse(script, content_type="application/javascript; charset=utf-8",
                        headers={"Cache-Control": "no-cache"})


@require_safe
def favicon(request):
    return redirect(static("icons/favicon.ico"))
