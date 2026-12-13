import json
from datetime import timedelta
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import MarketSnapshot

FEED_URL = "https://talasanj.info/api/v1/prices?unit=toman"
POLL_INTERVAL = timedelta(minutes=1)
MAX_RESPONSE_SIZE = 65_536


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPEN_FEED = build_opener(NoRedirect()).open


def retry_at(error, earliest):
    value = error.headers.get("Retry-After")
    if not value:
        return earliest
    try:
        try:
            timeout = timedelta(seconds=int(value))
            requested = timezone.now() + timeout
        except ValueError:
            requested = parsedate_to_datetime(value)
        return max(earliest, requested)
    except (TypeError, ValueError, OverflowError):
        return earliest


def fetch_prices():
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {settings.TALASANJ_API_KEY}",
        "X-Client-Name": "Zarrin",
    }
    if settings.TALASANJ_CLIENT_URL:
        headers["X-Client-Url"] = settings.TALASANJ_CLIENT_URL
    with OPEN_FEED(Request(FEED_URL, headers=headers), timeout=8) as response:
        body = response.read(MAX_RESPONSE_SIZE + 1)
    if len(body) > MAX_RESPONSE_SIZE:
        raise ValueError("Unexpected response size")
    feed = json.loads(body)
    prices = feed["prices"]
    gram = prices["gram18"]["price"]
    mithqal = prices["mazaneh"]["price"]
    updated = parse_datetime(feed["updated_at"])
    if (feed["unit"] != "toman" or not updated or timezone.is_naive(updated)
            or any(type(price) is not int or not 0 < price < 2**63 for price in (gram, mithqal))):
        raise ValueError("Unexpected market quote")
    return {"gram_price": gram, "mithqal_price": mithqal, "source_updated_at": updated}


def market_snapshot():
    if not settings.TALASANJ_API_KEY:
        return None
    snapshot, _ = MarketSnapshot.objects.get_or_create(pk=1)
    now = timezone.now()
    if snapshot.next_attempt_at and snapshot.next_attempt_at > now:
        return snapshot

    next_attempt = now + POLL_INTERVAL
    record = MarketSnapshot.objects.filter(pk=snapshot.pk)
    available = record.filter(Q(next_attempt_at__lte=now) | Q(next_attempt_at__isnull=True))
    if not available.update(next_attempt_at=next_attempt):
        snapshot.refresh_from_db()
        return snapshot

    changes = {"last_error": ""}
    try:
        quote = fetch_prices()
        if not snapshot.source_updated_at or quote["source_updated_at"] >= snapshot.source_updated_at:
            changes.update(quote)
        else:
            changes["last_error"] = "stale"
    except HTTPError as error:
        with error:
            changes["last_error"] = {
                401: "authorization", 403: "attribution", 429: "quota",
            }.get(error.code, "unavailable")
            if error.code == 429:
                changes["next_attempt_at"] = retry_at(error, next_attempt)
    except (URLError, OSError, TypeError, ValueError, KeyError):
        changes["last_error"] = "unavailable"

    record.filter(next_attempt_at=next_attempt).update(**changes)
    snapshot.refresh_from_db()
    return snapshot

