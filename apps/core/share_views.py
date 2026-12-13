from hashlib import sha256
import re
from secrets import token_urlsafe
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from .branding import APP_NAME
from .models import SharedDocument

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


def digest(token):
    return sha256(token.encode("ascii")).hexdigest()


def wants_json(request):
    return request.headers.get("Accept") == "application/json"


def share_url(request, token):
    path = reverse("public_share", args=[token])
    configured = settings.ZARRIN_PUBLIC_URL
    if configured:
        try:
            base = urlsplit(configured)
            if base.scheme in {"http", "https"} and base.hostname and not (
                base.username or base.password or base.query or base.fragment
            ):
                return configured + path
        except ValueError:
            pass
    return request.build_absolute_uri(path)


def share_document(request, template, context, title):
    html = render_to_string(template, {**context, "public_share": True}, request)
    token = token_urlsafe(32)
    url = share_url(request, token)
    SharedDocument.objects.create(token_digest=digest(token), title=title, html=html, created_by=request.user)
    payload = {
        "title": title,
        "url": url,
        "message": f"سلام، وقت بخیر.\n«{title}» برای شما در {APP_NAME} آماده است. برای مشاهده جزئیات، لینک زیر را باز کنید.\n\n{url}\n\nبا احترام، {APP_NAME}",
        "local_only": urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"},
    }
    if wants_json(request):
        response = JsonResponse(payload, status=201)
    else:
        response = render(request, "share_ready.html", {"title": "اشتراک‌گذاری", "share": payload})
    response.headers["Cache-Control"] = "private, no-store"
    return response


@require_safe
@never_cache
def public_share(request, token):
    if TOKEN_PATTERN.fullmatch(token):
        document = SharedDocument.objects.filter(token_digest=digest(token), revoked_at__isnull=True).first()
    else:
        document = None
    if document:
        response = HttpResponse(document.html)
    else:
        response = render(request, "shared_unavailable.html", status=404)
    headers = {
        "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                   "img-src 'self' data:; font-src 'self' data:; script-src 'none'; "
                                   "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "X-Robots-Tag": "noindex, nofollow, noarchive",
        "Referrer-Policy": "no-referrer",
    }
    for key, value in headers.items():
        response.headers[key] = value
    return response


@require_safe
def shared_documents(request):
    documents = SharedDocument.objects.filter(created_by=request.user).defer("html")
    return render(request, "shared_documents.html", {"title": "لینک‌های اشتراک‌گذاری", "documents": documents})


@require_POST
def revoke_share(request, pk):
    document = get_object_or_404(SharedDocument.objects.filter(created_by=request.user), pk=pk)
    SharedDocument.objects.filter(pk=document.pk, revoked_at__isnull=True).update(revoked_at=timezone.now(), html="")
    if wants_json(request):
        return JsonResponse({"revoked": True})
    messages.success(request, "لینک اشتراک‌گذاری غیرفعال شد.")
    return redirect("shared_documents")

