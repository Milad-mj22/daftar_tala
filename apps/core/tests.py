from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch
from types import SimpleNamespace
from urllib.parse import urlsplit
import uuid
from zipfile import ZipFile
from xml.etree import ElementTree

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
import jdatetime
from PIL import Image

from apps.contacts.models import Contact
from apps.accounting.models import Entry
from apps.core.money import grouped_money, money_words
from apps.core.models import FiscalYear, SharedDocument, Shop
from apps.core.templatetags.ui import fa
from apps.conversions.models import Conversion
from apps.gold.models import Purity
from apps.inventory.models import Movement
from apps.invoices.models import ChargeType, Invoice
from apps.settlements.models import Method, Settlement
from apps.units.models import Unit


class WorkspaceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("admin-test", password="temporary-test-password")
        self.client.force_login(self.user)
        self.date = jdatetime.date.fromgregorian(date=timezone.localdate() - timedelta(days=1)).strftime("%Y/%m/%d")
        self.person = Contact.objects.create(name="طرف نمونه", roles=["customer"])
        self.gram = Unit.objects.get(code="gram")
        self.purity = Purity.objects.get(value=750)
        self.target = Purity.objects.get(value=752)

    @staticmethod
    def management(prefix, count):
        return {f"{prefix}-TOTAL_FORMS": count, f"{prefix}-INITIAL_FORMS": 0}

    def invoice(self):
        data = {
            "date": self.date, "token": uuid.uuid4(), "kind": "sale", "contact": self.person.pk,
            **self.management("lines", 2),
        }
        labor = ChargeType.objects.get(category="labor", basis=ChargeType.Basis.BASE)
        for index in range(2):
            prefix = f"lines-{index}-"
            data.update({prefix + key: value for key, value in {
                "description": "انگشتر", "weight": "۲٫۵", "unit": self.gram.pk, "purity": self.purity.pk,
                "gram_price": "۱٬۰۰۰",
            }.items()})
            data.update({**self.management(f"charges-{index}", 1), f"charges-{index}-0-type": labor.pk,
                         f"charges-{index}-0-rate": "۱۰"})
        response = self.client.post(reverse("new_invoice"), data)
        self.assertEqual(response.status_code, 302, response.context and response.context.get("form"))
        return Invoice.objects.get()

    def test_create_and_render_every_workspace(self):
        invoice = self.invoice()
        self.assertEqual(invoice.total, Decimal("5500"))
        self.assertEqual(Movement.objects.count(), 2)
        response = self.client.post(reverse("settle_invoice", args=[invoice.pk]), {
            **self.management("payments", 2),
            "payments-0-date": self.date, "payments-0-token": uuid.uuid4(), "payments-0-amount": "500",
            "payments-0-method": Method.objects.filter(instrument="cash").first().pk,
            "payments-1-date": self.date, "payments-1-token": uuid.uuid4(), "payments-1-amount": "5",
            "payments-1-method": Method.objects.get(instrument="usd").pk, "payments-1-usd_rate": "1000",
        })
        self.assertEqual(response.status_code, 302)
        settlement = Settlement.objects.filter(instrument="usd").get()
        for name, args in [
            ("dashboard", []), ("contacts", []), ("contact", [self.person.pk]), ("edit_contact", [self.person.pk]),
            ("adjustment", [self.person.pk]), ("entry", [settlement.entries.get(instrument="cash").pk]),
            ("invoices", []), ("invoice", [invoice.pk]), ("new_invoice", []), ("print_invoice", [invoice.pk]),
            ("settlements", []), ("settlement", [settlement.pk]), ("new_settlement", []),
            ("settle_invoice", [invoice.pk]), ("inventory", []), ("new_movement", []), ("quote", []),
            ("conversions", []), ("new_conversion", []), ("reports", []), ("preferences", []),
            ("preference_section", ["units"]), ("edit_preference", ["units", self.gram.pk]),
        ]:
            with self.subTest(page=name):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'dir="rtl"')
        for kind in ("trade", "unpaid", "debt", "credit", "ledger", "stock", "conversion", "usd", "gold", "margin"):
            with self.subTest(report=kind):
                response = self.client.get(reverse("reports"), {"kind": kind, "format": "xlsx"})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.content.startswith(b"PK"))
                with ZipFile(BytesIO(response.content)) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertIn(b'rightToLeft="1"', archive.read("xl/worksheets/sheet1.xml"))

    def test_batch_is_atomic_if_second_settlement_exceeds_balance(self):
        invoice = self.invoice()
        cash = Method.objects.filter(instrument="cash").first().pk
        data = self.management("payments", 2)
        for index in range(2):
            data.update({f"payments-{index}-date": self.date, f"payments-{index}-token": uuid.uuid4(),
                         f"payments-{index}-method": cash, f"payments-{index}-amount": 4000})
        response = self.client.post(reverse("settle_invoice", args=[invoice.pk]), data)
        self.assertContains(response, "از مانده فاکتور بیشتر است")
        self.assertFalse(Settlement.objects.exists())

    def test_invoice_costing_uses_recorded_receipts_and_keeps_profit_internal(self):
        response = self.client.post(reverse("new_movement"), {
            "date": self.date, "token": uuid.uuid4(), "kind": "initial", "unit": self.gram.pk,
            "purity": self.purity.pk, "weight": "۵", "cost_amount": "۱٬۰۰۰", "notes": "موجودی آغاز",
        })
        self.assertEqual(response.status_code, 302)
        first = Movement.objects.get()
        self.assertEqual(first.cost_amount, Decimal(1000))
        second = Movement.objects.create(date=first.date, grams=Decimal(5), kind=Movement.Kind.IN,
                                         purity=self.purity.value)
        invoice = self.invoice()
        page = self.client.get(reverse("invoice", args=[invoice.pk]))
        self.assertIsNone(page.context["gross"].profit)
        self.assertContains(page, "نامشخص")
        response = self.client.post(reverse("movement_cost", args=[second.pk]), {"cost_amount": "۲,۰۰۰"})
        self.assertEqual(response.status_code, 302)
        page = self.client.get(reverse("invoice", args=[invoice.pk]))
        self.assertEqual(page.context["gross"].cost, 1500)
        self.assertEqual(page.context["gross"].profit, 4000)
        self.assertContains(page, "۴,۰۰۰")
        self.assertNotContains(self.client.get(reverse("print_invoice", args=[invoice.pk])), "سود ناخالص")
        report_url = reverse("reports")
        report = self.client.get(report_url, {"kind": "gross_profit", "start": self.date})
        self.assertEqual(report.context["rows"][0][5].value, 4000)
        self.assertEqual(self.client.get(report_url, {"kind": "gross_profit", "format": "xlsx"}).status_code, 200)
        self.assertEqual(self.client.post(reverse("share_report"), {"kind": "gross_profit"}).status_code, 403)

    def test_batch_conversion_and_stock(self):
        token = uuid.uuid4()
        data = {
            **self.management("rows", 2), "date": self.date, "token": token,
            "account": "1", "contact": self.person.pk, "inventory": "on",
        }
        for index in range(2):
            data.update({f"rows-{index}-weight": "100", f"rows-{index}-unit": self.gram.pk,
                         f"rows-{index}-source": self.purity.pk, f"rows-{index}-target": self.target.pk})
        self.assertRedirects(self.client.post(reverse("new_conversion"), data), reverse("conversions"))
        self.assertRedirects(self.client.post(reverse("new_conversion"), data), reverse("conversions"))
        self.assertEqual(Conversion.objects.count(), 2)
        self.assertEqual(Movement.objects.count(), 4)
        self.assertEqual(self.person.entries.count(), 4)

    def test_permissions_and_print_fallback(self):
        invoice = self.invoice()
        with patch("apps.core.exports.chromium", return_value=None):
            response = self.client.get(reverse("print_invoice", args=[invoice.pk]), {"format": "pdf", "paper": "A5"})
            self.assertContains(response, "@page{size:A5")
            self.assertContains(response, "چاپ / ذخیره به PDF")
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("dashboard")), "/login/?next=/")
        self.client.force_login(get_user_model().objects.create_user("plain"))
        self.assertEqual(self.client.get(reverse("invoice", args=[invoice.pk])).status_code, 403)

    def test_settings_validate_and_update_base_data(self):
        url = reverse("edit_preference", args=["units", self.gram.pk])
        invalid = self.client.post(url, {"name": "گرم", "code": "gram", "grams": "2", "active": "on"})
        self.assertContains(invalid, "گرم واحد پایه است")
        mithqal = Unit.objects.get(code="mithqal")
        url = reverse("edit_preference", args=["units", mithqal.pk])
        response = self.client.post(url, {"name": "مثقال", "code": "mithqal", "grams": "۴٫۶۱", "active": "on"})
        self.assertEqual(response.status_code, 302)
        mithqal.refresh_from_db()
        self.assertEqual(mithqal.grams, Decimal("4.61"))

    def test_weight_preview_and_print_identity_snapshot(self):
        response = self.client.get(reverse("weight_preview"), {
            "amount": "۱۰۰", "unit": self.gram.pk, "source": self.purity.pk, "target": self.target.pk,
        })
        self.assertEqual(response.json(), {"grams": "۱۰۰", "mithqals": "۲۱٫۷۰۱", "after": "۹۹٫۷۳۴", "difference": "-۰٫۲۶۶"})
        invoice = self.invoice()
        original_name = self.person.name
        self.person.name = "نام جدید"
        self.person.save()
        printed = self.client.get(reverse("print_invoice", args=[invoice.pk]))
        self.assertContains(printed, original_name)
        self.assertNotContains(printed, self.person.name)

    def test_invoice_add_buttons_preserve_draft_without_javascript(self):
        url = reverse("new_invoice")
        token = uuid.uuid4()
        data = {
            "token": token, "contact": self.person.pk, "date": self.date, "kind": "sale",
            **self.management("lines", 1), **self.management("charges-0", 0),
            "lines-0-description": "انگشتر", "lines-0-weight": "۲٫۵", "lines-0-unit": self.gram.pk,
            "lines-0-purity": self.purity.pk, "lines-0-gram_price": 1000,
        }
        added_charge = self.client.post(url, {**data, "add_row": "charges-0"})
        self.assertContains(added_charge, 'name="charges-0-0-type"')
        self.assertNotContains(added_charge, 'class="errorlist')
        data.update({
            "charges-0-TOTAL_FORMS": 1, "charges-0-0-rate": 10,
            "charges-0-0-type": ChargeType.objects.get(category="labor", basis=ChargeType.Basis.BASE).pk,
        })

        added_item = self.client.post(url, {**data, "add_row": "lines"})
        self.assertContains(added_item, 'name="lines-1-description"')
        self.assertNotContains(added_item, 'class="errorlist')
        self.assertEqual(added_item.context["line_sets"][0][0]["description"].value(), "انگشتر")
        self.assertEqual(added_item.context["line_sets"][0][1].forms[0]["rate"].value(), "10")
        self.assertEqual(added_item.context["line_sets"][1][0]["unit"].value(), str(self.gram.pk))
        self.assertFalse(Invoice.objects.exists())

    def test_invoice_gold_percentage_is_added_to_750_obligation(self):
        url = reverse("new_invoice")
        self.assertEqual(self.client.get(url).context["form"]["gold_purity"].value(), self.purity.pk)
        charge = ChargeType.objects.get(basis=ChargeType.Basis.GOLD)
        data = {
            "token": uuid.uuid4(), "contact": self.person.pk, "date": self.date, "kind": "sale",
            **self.management("lines", 1), **self.management("charges-0", 1),
            "lines-0-description": "انگشتر", "lines-0-weight": "۷۵", "lines-0-unit": self.gram.pk,
            "lines-0-purity": self.target.pk, "lines-0-gram_price": 1000,
            "charges-0-0-type": charge.pk, "charges-0-0-rate": "۱۰",
        }
        rejected = self.client.post(url, data)
        self.assertContains(rejected, "عیار تعهد طلایی فاکتور را انتخاب کنید")
        self.assertFalse(Invoice.objects.exists())
        response = self.client.post(url, {**data, "gold_purity": self.purity.pk})
        self.assertEqual(response.status_code, 302)
        invoice = Invoice.objects.get()
        line = invoice.lines.get()
        self.assertEqual(invoice.reference_purity, 750)
        self.assertEqual(line.reference_grams, Decimal("75.2"))
        self.assertEqual(line.charges.get().gold_grams, Decimal("7.52"))
        self.assertEqual(invoice.due, Decimal("82.72"))
        self.assertEqual(invoice.total, Decimal("75000"))
        self.assertEqual(invoice.movements.get().grams, Decimal("-75"))
        self.assertEqual(invoice.entries.get().amount, invoice.due)
        self.assertContains(self.client.get(reverse("print_invoice", args=[invoice.pk])), "تبدیل‌شده به عیار ۷۵۰")
        preview = self.client.get(reverse("weight_preview"), {
            "invoice": "1", "source": self.target.pk, "amount": "۷۵", "unit": self.gram.pk, "gold_rate": "۱۰",
        })
        self.assertEqual(preview.json()["gold_total"], "۸۲٫۷۲")
        line_preview = self.client.post(reverse("invoice_line_preview"), {
            "weight": "75", "unit": self.gram.pk, "purity": self.target.pk,
            **self.management("charges", 1), "charges-0-type": charge.pk, "charges-0-rate": "10",
        }).json()
        self.assertEqual(line_preview["reference_purity"], "۷۵۰")
        self.assertEqual(line_preview["gold_total"], preview.json()["gold_total"])

    def test_selected_purity_rate_uses_talasanj_and_shop_currency(self):
        url = reverse("invoice_gram_rate", args=[self.target.pk])
        quote = SimpleNamespace(gram_price=15_000_000, source_updated_at=timezone.now(), last_error="")
        with patch("apps.invoices.views.market_snapshot", return_value=quote):
            self.assertEqual(self.client.get(url).json()["rate"], "150400000")
            Shop.objects.filter(pk=1).update(currency="تومان")
            self.assertEqual(self.client.get(url).json()["rate"], "15040000")
            quote.source_updated_at -= timedelta(minutes=10)
            self.assertIn("آخرین نرخ ذخیره‌شده", self.client.get(url).json()["status"])
        with patch("apps.invoices.views.market_snapshot", return_value=None):
            self.assertNotIn("rate", self.client.get(url).json())

    def test_amount_words_and_grouping_in_print_and_excel(self):
        self.assertEqual(grouped_money(Decimal("-1234567.05")), "-۱,۲۳۴,۵۶۷٫۰۵")
        self.assertEqual(money_words(Decimal("-1234567.05")),
                         "منفی یک میلیون و دویست و سی و چهار هزار و پانصد و شصت و هفت ممیز صفر پنج")
        invoice = self.invoice()
        printed = self.client.get(reverse("print_invoice", args=[invoice.pk]))
        self.assertContains(printed, "۵,۵۰۰")
        self.assertContains(printed, "پنج هزار و پانصد ریال")
        report = self.client.get(reverse("reports"), {"kind": "trade", "format": "xlsx"})
        with ZipFile(BytesIO(report.content)) as archive:
            sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn('s="1"><v>5500</v>', sheet)
            self.assertIn("پنج هزار و پانصد ریال", sheet)

    def test_export_headers_use_compact_single_line_styles(self):
        self.invoice()
        spreadsheet = self.client.get(reverse("reports"), {"kind": "trade", "format": "xlsx"})
        with ZipFile(BytesIO(spreadsheet.content)) as archive:
            sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            styles = ElementTree.fromstring(archive.read("xl/styles.xml"))
        first_row = sheet.find("{*}sheetData/{*}row")
        self.assertTrue(all(cell.attrib["s"] == "3" for cell in first_row))
        widths = sheet.findall("{*}cols/{*}col")
        self.assertEqual(len(widths), len(first_row))
        self.assertTrue(all(float(col.attrib["width"]) >= 10 for col in widths))
        self.assertEqual(styles.findall("{*}fonts/{*}font/{*}sz")[0].attrib["val"], "9")
        self.assertEqual(styles.findall("{*}cellXfs/{*}xf")[3].find("{*}alignment").attrib["wrapText"], "0")

        report = self.client.get(reverse("reports"), {"kind": "gold", "format": "print"})
        self.assertContains(report, "@page{size:A4 landscape")
        self.assertContains(report, "thead th{white-space:nowrap;")
        self.assertContains(report, "font-size:8pt")

    def test_used_token_with_changed_rows_keeps_draft_for_new_invoice(self):
        url = reverse("new_invoice")
        original = self.invoice()
        blank = self.client.get(url)
        self.assertIn("no-store", blank.headers["Cache-Control"])
        self.assertNotEqual(blank.context["form"]["token"].value(), original.token)
        data = {
            "token": original.token, "contact": self.person.pk, "date": self.date, "kind": "sale",
            **self.management("lines", 1), **self.management("charges-0", 0),
            "lines-0-description": "گردنبند جدید", "lines-0-weight": "۲٫۵", "lines-0-unit": self.gram.pk,
            "lines-0-purity": self.purity.pk, "lines-0-gram_price": "۴٬۰۰۰",
        }
        retry = self.client.post(url, data)
        self.assertContains(retry, "اطلاعات فعلی حفظ شد")
        self.assertContains(retry, "گردنبند جدید")
        self.assertEqual(Invoice.objects.count(), 1)
        data["token"] = retry.context["form"]["token"].value()
        self.assertEqual(self.client.post(url, data).status_code, 302)
        document = Invoice.objects.exclude(pk=original.pk).get()
        self.assertEqual(document.total, Decimal("10000"))
        self.assertRedirects(self.client.post(url, data), reverse("invoice", args=[document.pk]))
        self.assertEqual(Invoice.objects.count(), 2)

    def test_preview_calculates_grams_and_monetary_words_with_charge(self):
        url = reverse("invoice_line_preview")
        mithqal = Unit.objects.get(code="mithqal")
        charge = ChargeType.objects.get(category="labor", basis=ChargeType.Basis.BASE)
        base = {"weight": "۲", "unit": mithqal.pk, **self.management("charges", 0)}
        self.assertEqual(self.client.post(url, base).json()["grams"], "۹٫۲۱۶")
        response = self.client.post(url, {
            **base, "purity": self.purity.pk, "gram_price": "۱,۰۰۰", **self.management("charges", 1),
            "charges-0-type": charge.pk, "charges-0-rate": "۱۰",
        })
        self.assertEqual(response.json()["total"], "۱۰,۱۳۸")
        self.assertEqual(response.json()["total_words"], "ده هزار و صد و سی و هشت ریال")

    def test_blank_rate_on_submission_is_filled_from_shared_market_quote(self):
        data = {
            "token": uuid.uuid4(), "contact": self.person.pk, "date": self.date, "kind": "sale",
            **self.management("lines", 2), **self.management("charges-0", 0), **self.management("charges-1", 0),
            "lines-0-description": "گردنبند", "lines-0-weight": "۲", "lines-0-unit": self.gram.pk,
            "lines-0-purity": self.target.pk, "lines-0-gram_price": "",
            "lines-1-unit": self.gram.pk, "lines-1-gram_price": "0",
        }
        snapshot = SimpleNamespace(gram_price=15_000_000, source_updated_at=timezone.now(), last_error="")
        with patch("apps.invoices.views.market_snapshot", return_value=snapshot):
            self.assertEqual(self.client.post(reverse("new_invoice"), data).status_code, 302)
        invoice = Invoice.objects.get()
        self.assertEqual(invoice.lines.get().gram_price, Decimal("150400000"))

    def test_jalali_calendar_places_leap_esfand_days_correctly(self):
        url = reverse("invoice_calendar")
        response = self.client.get(url, {"year": 1403, "month": 12}).json()
        self.assertEqual(response["days"], 30)
        self.assertEqual(response["offset"], 4)
        self.assertEqual(self.client.get(url, {"year": 1404, "month": 12}).json()["days"], 29)
        self.assertEqual(self.client.get(url, {"year": 1404, "month": 13}).status_code, 400)
        self.assertContains(self.client.get(reverse("new_invoice")), f'data-jalali-calendar="{url}"')

    def test_create_year_transfers_only_selected_balances_and_switches_scope(self):
        source = FiscalYear.objects.get()
        invoice = self.invoice()
        Movement.objects.create(date=invoice.date, kind=Movement.Kind.IN, purity=752, grams=Decimal(2),
                                cost_amount=Decimal(3500), cost_currency="ریال")
        for instrument, purity, currency, amount in [
            ("usd", None, "", "200"), ("gold", 752, "", "-3"), ("cash", None, "ریال", "2500"),
        ]:
            Entry.objects.create(contact=self.person, date=invoice.date, kind=Entry.Kind.ADJUSTMENT,
                                 instrument=instrument, purity=purity, currency=currency, amount=Decimal(amount))
        date = invoice.date + timedelta(days=2)
        jalali = jdatetime.date.fromgregorian(date=date).strftime("%Y/%m/%d")
        form_data = {"name": "دوره جدید زرین", "starts_on": jalali, "source": source.pk,
                     "transfers": ["cash", "stock"]}
        result = self.client.post(reverse("new_fiscal_year"), form_data, follow=True)
        self.assertRedirects(result, reverse("fiscal_years"))
        self.assertContains(result, "data-fiscal-success")
        self.assertContains(result, "مانده‌های انتخاب‌شده به افتتاحیه منتقل شدند.")
        target = FiscalYear.objects.get(name=form_data["name"])
        source.refresh_from_db()
        self.assertEqual(source.ends_on, date - timedelta(days=1))
        self.assertEqual(self.client.session["fiscal_year"], target.pk)
        opening = target.scope(self.person.entries.all()).get()
        self.assertEqual((opening.kind, opening.instrument, opening.amount), ("opening", "cash", Decimal(8000)))
        transferred = target.scope(Movement.objects.all())
        self.assertEqual(transferred.get(purity=750).grams, Decimal("-5"))
        self.assertEqual(transferred.get(purity=752).cost_amount, Decimal(3500))
        self.assertEqual(self.client.get(reverse("invoice", args=[invoice.pk])).status_code, 404)
        self.assertContains(self.client.get(reverse("fiscal_years")), target.name)
        rejected = self.client.post(reverse("new_movement"), {
            "token": uuid.uuid4(), "date": self.date, "kind": "in", "purity": self.purity.pk,
            "unit": self.gram.pk, "weight": 5, "notes": "تاریخ خارج از دوره",
        })
        self.assertContains(rejected, "محدوده سال مالی")
        self.assertRedirects(self.client.post(reverse("select_fiscal_year", args=[source.pk])), reverse("dashboard"))
        self.assertContains(self.client.get(reverse("invoices")), invoice.number)
        self.assertEqual(Invoice.objects.count(), 1)

    def test_fiscal_year_bootstrap_rejects_moving_existing_documents(self):
        invoice = self.invoice()
        active = FiscalYear.objects.get()
        denied = self.client.post(reverse("new_fiscal_year"), {
            "name": "دوره هم‌پوشان", "starts_on": self.date, "source": active.pk, "transfers": ["cash"],
        })
        self.assertContains(denied, "سندی در تاریخ شروع پیشنهادی")
        self.assertContains(denied, "data-fiscal-form-errors")
        self.assertContains(denied, "دوره هم‌پوشان")
        self.assertNotContains(denied, "data-fiscal-success")
        self.assertEqual(FiscalYear.objects.count(), 1)
        self.assertEqual(Invoice.objects.get().pk, invoice.pk)

    def test_incomplete_fiscal_year_form_shows_error_summary(self):
        response = self.client.post(reverse("new_fiscal_year"), {"name": "دوره ناقص", "starts_on": "bad-date"})
        self.assertContains(response, "سال مالی ایجاد نشد")
        self.assertContains(response, "data-fiscal-form-errors")
        self.assertContains(response, "تاریخ شمسی را مانند")
        self.assertContains(response, "دوره ناقص")
        self.assertNotContains(response, "data-fiscal-success")
        self.assertEqual(FiscalYear.objects.count(), 1)

    @override_settings(ZARRIN_PUBLIC_URL="https://zarrin.example")
    def test_share_report_preserves_filters_and_allows_unauthenticated_view(self):
        invoice = self.invoice()
        endpoint = reverse("share_report")
        response = self.client.post(endpoint, {"kind": "trade", "contact": self.person.pk},
                                    HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 201)
        share = response.json()
        path = urlsplit(share["url"]).path
        self.assertTrue(share["url"].startswith("https://zarrin.example/s/"))
        self.assertIn(share["url"], share["message"])
        self.assertFalse(share["local_only"])
        self.person.name = "نام جدید بعد از اشتراک"
        self.person.save()
        public = Client().get(path)
        self.assertContains(public, fa(invoice.number))
        self.assertNotContains(public, self.person.name)
        self.assertNotContains(public, '<nav class="tools">')
        self.assertIn("noindex", public.headers["X-Robots-Tag"])
        self.assertIn("no-store", public.headers["Cache-Control"])

        rejected = self.client.post(endpoint, {"kind": "trade", "start": "not-a-date"}, HTTP_ACCEPT="application/json")
        self.assertEqual(rejected.status_code, 400)
        self.assertIn("تاریخ شمسی", rejected.json()["error"])
        self.assertEqual(SharedDocument.objects.count(), 1)

    def test_invoice_share_is_post_only_and_its_owner_can_revoke_it(self):
        invoice = self.invoice()
        url = reverse("share_invoice", args=[invoice.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(url).status_code, 403)
        first = self.client.post(url, HTTP_ACCEPT="application/json")
        self.assertEqual(first.status_code, 201)
        public_url = urlsplit(first.json()["url"]).path
        self.assertContains(Client().get(public_url), "نسخه اشتراک‌گذاری‌شده")
        document = SharedDocument.objects.get()
        other = Client()
        other.force_login(get_user_model().objects.create_user("other-share-user"))
        self.assertEqual(other.post(reverse("revoke_share", args=[document.pk])).status_code, 404)
        self.assertRedirects(self.client.post(reverse("revoke_share", args=[document.pk])), reverse("shared_documents"))
        self.assertEqual(Client().get(public_url).status_code, 404)

    def test_pwa_is_available_before_login_with_installable_icons(self):
        guest = Client()
        manifest_url = reverse("pwa_manifest")
        response = guest.get(manifest_url)
        self.assertEqual(response.headers["Content-Type"], "application/manifest+json")
        manifest = response.json()
        self.assertEqual(manifest["name"], "دفتر طلا")
        self.assertEqual(manifest["start_url"], reverse("dashboard"))
        self.assertEqual(manifest["display"], "standalone")
        for icon in manifest["icons"]:
            file = finders.find(icon["src"].removeprefix("/static/"))
            self.assertIsNotNone(file)
            with Image.open(file) as image:
                self.assertEqual(image.size, tuple(map(int, icon["sizes"].split("x"))))
        landing = guest.get(reverse("login"))
        self.assertContains(landing, manifest_url)
        self.assertContains(landing, "نصب برنامه")
        self.assertRedirects(guest.get("/favicon.ico"), "/static/icons/favicon.ico", fetch_redirect_response=False)
        worker = guest.get(reverse("pwa_service_worker"))
        self.assertEqual(worker.headers["Cache-Control"], "no-cache")
        self.assertContains(worker, 'request.method !== "GET"')
        self.assertNotContains(worker, "caches.open")

    def test_gold_vat_charges_only_taxable_services_and_is_reported(self):
        FiscalYear.objects.update(gold_vat_rate=Decimal(10))
        labor = ChargeType.objects.get(category="labor", basis="base")
        profit = ChargeType.objects.get(category="profit", basis="running")
        fee = ChargeType.objects.create(name="حق العمل", category=ChargeType.Category.FEE,
                                        basis=ChargeType.Basis.FIXED, order=30)
        charges = self.management("charges-0", 3)
        for index, (rule, rate) in enumerate(((labor, 10), (profit, 10), (fee, 400))):
            charges.update({f"charges-0-{index}-type": rule.pk, f"charges-0-{index}-rate": rate})
        data = {
            "token": uuid.uuid4(), "contact": self.person.pk, "date": self.date, "kind": "sale", "gold_vat": "on",
            **self.management("lines", 1), **charges, "lines-0-description": "مصنوع طلا", "lines-0-weight": 10,
            "lines-0-unit": self.gram.pk, "lines-0-purity": self.purity.pk, "lines-0-gram_price": 1000,
        }
        rejected = self.client.post(reverse("new_invoice"), {**data, "gold_purity": self.purity.pk})
        self.assertContains(rejected, "تعهد پولی فعال کنید")
        self.assertEqual(self.client.post(reverse("new_invoice"), data).status_code, 302)
        invoice = Invoice.objects.get()
        vat = invoice.lines.get().charges.get(basis="gold_vat")
        self.assertEqual(vat.taxable_amount, Decimal(2500))
        self.assertEqual(vat.total, Decimal(250))
        self.assertEqual(invoice.total, Decimal(12750))
        self.assertContains(self.client.get(reverse("reports"), {"kind": "vat"}), "۲,۵۰۰")
        self.assertRedirects(self.client.post(reverse("cancel_invoice", args=[invoice.pk]), {"reason": "آزمون ابطال"}),
                             reverse("invoice", args=[invoice.pk]))
        events = self.client.get(reverse("reports"), {"kind": "vat"}).context["rows"]
        self.assertEqual({row[3]: row[-1].value for row in events}, {"صدور": Decimal(250), "ابطال": Decimal(-250)})

