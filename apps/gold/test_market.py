from datetime import timedelta
from email.message import Message
from io import BytesIO
import json
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .market import FEED_URL, fetch_prices
from .models import MarketSnapshot


class MarketPricesTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("market-test"))
        self.url = reverse("market_prices")

    @override_settings(TALASANJ_API_KEY="")
    @patch("apps.gold.market.OPEN_FEED")
    def test_keyless_footer_uses_official_widget(self, http):
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, 'https://talasanj.info/widget?items=gram18,mazaneh')
        self.assertContains(page, "قیمت‌ها از طلاسنج")
        self.assertNotContains(page, "data-market-prices=")
        self.client.get(self.url)
        http.assert_not_called()

    @override_settings(TALASANJ_API_KEY="test-key", TALASANJ_CLIENT_URL="https://example.test/login/")
    @patch("apps.gold.market.OPEN_FEED")
    def test_authentication_headers_and_price_parsing(self, http):
        time = timezone.now().isoformat()
        http.return_value = BytesIO(json.dumps({
            "unit": "toman", "updated_at": time,
            "prices": {"gram18": {"price": 2345}, "mazaneh": {"price": 6789}},
        }).encode())
        self.assertEqual(fetch_prices()["mithqal_price"], 6789)
        request = http.call_args.args[0]
        self.assertEqual(request.full_url, FEED_URL)
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(request.get_header("X-client-url"), "https://example.test/login/")
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, f'data-market-prices="{self.url}"')
        self.assertNotContains(page, "test-key")

    @override_settings(TALASANJ_API_KEY="test-key")
    @patch("apps.gold.market.fetch_prices")
    def test_shared_minute_and_last_quote_preserved_after_outage(self, api):
        updated = timezone.now()
        api.return_value = {"gram_price": 1234, "mithqal_price": 5555, "source_updated_at": updated}
        first = self.client.get(self.url)
        self.assertIn("no-store", first.headers["Cache-Control"])
        first = first.json()
        self.assertEqual(first["gram_price"], "۱۲,۳۴۰")
        self.assertEqual(first["currency"], "ریال")
        self.assertEqual(self.client.get(self.url).json(), first)
        self.assertEqual(api.call_count, 1)

        MarketSnapshot.objects.update(next_attempt_at=updated - timedelta(seconds=1))
        api.side_effect = URLError("unreachable")
        stale = self.client.get(self.url).json()
        self.assertEqual(api.call_count, 2)
        self.assertEqual(stale["source_updated_at"], updated.isoformat())
        self.assertEqual(stale["mithqal_price"], "۵۵,۵۵۰")
        self.assertEqual(stale["status"], "دریافت نرخ تازه ممکن نشد.")
        self.client.get(self.url)
        self.assertEqual(api.call_count, 2)

    @override_settings(TALASANJ_API_KEY="test-key")
    @patch("apps.gold.market.fetch_prices")
    def test_provider_retry_after_is_respected(self, api):
        headers = Message()
        headers["Retry-After"] = "3600"
        api.side_effect = HTTPError(FEED_URL, 429, "Quota", headers, BytesIO())
        response = self.client.get(self.url)
        self.assertEqual(response.json()["status"], "سهمیه درخواست طلاسنج موقتاً پر شده است.")
        snapshot = MarketSnapshot.objects.get()
        self.assertGreater(snapshot.next_attempt_at, timezone.now() + timedelta(minutes=59))
        self.client.get(self.url)
        api.assert_called_once()

    @override_settings(TALASANJ_API_KEY="test-key")
    @patch("apps.gold.market.fetch_prices")
    def test_login_is_required(self, api):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"/login/?next={self.url}")
        api.assert_not_called()

