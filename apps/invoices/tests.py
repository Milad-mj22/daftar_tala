from decimal import Decimal as D
from datetime import timedelta
import uuid
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from apps.accounting.services import balances
from apps.contacts.models import Contact
from apps.conversions.services import record_batch
from apps.core.models import FiscalYear, Shop
from apps.gold.models import Purity
from apps.inventory.models import Movement
from apps.inventory.costing import inventory_costs, sale_profit
from apps.inventory.services import stock_totals
from apps.settlements.models import Method, Settlement
from apps.settlements.services import record_settlement, reverse_settlement
from apps.units.models import Unit
from .models import ChargeType, Invoice
from .services import LineInput, invoice_summary, issue_invoice, void_invoice


class DocumentTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("operator")
        self.contact = Contact.objects.create(name="طرف حساب")
        self.date = timezone.localdate() - timedelta(days=1)
        self.gram = Unit.objects.get(code="gram")
        self.purity = Purity.objects.get(value=750)

    def issue(self, purity=None, kind="sale", price="100", items=None):
        self.header = dict(date=self.date, token=uuid.uuid4(), kind=kind, contact=self.contact,
                           gold_purity=purity, notes="")
        self.items = items or [LineInput(dict(description="شمش", item_type="", weight=D("20"),
                           unit=self.gram, purity=self.purity, gram_price=D(price), notes=""), [])]
        return issue_invoice(self.header, self.items, self.user)

    def settlement(self, invoice, instrument, amount, **kwargs):
        data = dict(token=uuid.uuid4(), date=self.date + timedelta(days=1), notes="", amount=D(amount),
                    method=Method.objects.filter(instrument=instrument).first(),
                    contact=self.contact, direction=Settlement.Direction.RECEIVE, **kwargs)
        return record_settlement(data, self.user, invoice), data

    def test_mixed_settlement_and_reversal(self):
        invoice = self.issue()
        self.assertEqual(issue_invoice(self.header, self.items, self.user), invoice)
        self.settlement(invoice, "cash", "500")
        self.settlement(invoice, "usd", "5", usd_rate=D(100))
        settlement, data = self.settlement(invoice, "gold", "2", unit=self.gram, purity=self.purity, gold_rate=D(500))
        self.assertEqual(record_settlement(data, self.user, invoice), settlement)
        self.assertEqual(invoice_summary(invoice)["remaining"], 0)
        expected = {("cash", None, "ریال"): D(0), ("usd", None, ""): D(0), ("gold", 750, ""): D(0)}
        self.assertEqual(balances(self.contact.entries.all()), expected)
        self.assertEqual(list(settlement.entries.filter(instrument="gold").values_list("amount", flat=True)),
                         [D(2), D(-2)])
        self.assertEqual(stock_totals(Movement.objects.all()), {750: D(-18)})
        with self.assertRaises(ValidationError):
            self.settlement(invoice, "cash", "1")
        void_invoice(invoice, self.user, "ابطال")
        self.assertEqual(balances(self.contact.entries.all()), expected)
        self.assertEqual(stock_totals(Movement.objects.all()), {750: 0})
        self.assertEqual(Settlement.objects.filter(voided_at__isnull=False).count(), 3)

    def test_sales_cost_uses_purchase_currency_and_excludes_sales_tax(self):
        shop = Shop.current()
        shop.currency = "تومان"
        shop.save(update_fields=["currency"])
        self.issue(kind="purchase", price="50")
        shop.currency = "ریال"
        shop.save(update_fields=["currency"])
        self.issue(kind="purchase", price="700")
        tax = ChargeType.objects.create(name="مالیات", basis="fixed", category="tax")
        item = LineInput(dict(description="شمش", item_type="", weight=D(20), unit=self.gram,
                              purity=self.purity, gram_price=D(800), notes=""),
                         [dict(type=tax, rate=D(1000))])
        invoice = self.issue(items=[item])
        year = FiscalYear.objects.get()
        _, costs = inventory_costs(year)
        totals, _ = sale_profit(invoice, invoice.lines.prefetch_related("charges"), costs)
        self.assertEqual((totals.revenue, totals.cost, totals.profit), (16000, 12000, 4000))
        void_invoice(invoice, self.user, "ابطال")
        stock, _ = inventory_costs(year)
        self.assertEqual((stock[750].grams, stock[750].amount), (40, 24000))

    def test_purchase_gold_conversion_and_independent_dollars(self):
        invoice = self.issue(purity=self.purity, kind="purchase")
        target = Purity.objects.get(value=752)
        settlement, _ = self.settlement(invoice, "gold", "10", unit=self.gram, purity=target)
        self.assertEqual(settlement.applied, D("10.026666666667"))
        self.assertEqual(invoice_summary(invoice)["remaining"], D("9.973333333333"))
        reverse_settlement(settlement, self.user, "اصلاح")
        self.settlement(None, "usd", "3", usd_rate=D(100))
        self.assertEqual(balances(self.contact.entries.all()), {
            ("gold", 750, ""): D(-20), ("gold", 752, ""): D(0), ("usd", None, ""): D(-3),
        })
        self.assertEqual(invoice_summary(invoice)["remaining"], D(20))

    def test_exact_persistence_and_snapshot(self):
        invoice = self.issue(price="9999999.123456789012")
        line = invoice.lines.get()
        self.assertEqual(line.gram_price, D("9999999.123456789012"))
        self.assertEqual(line.sots, D(20000))
        unit = Unit.objects.get(code="sot")
        unit.grams = D(".002")
        unit.save()
        self.assertEqual(invoice.lines.get().sots, D(20000))
        self.assertEqual(Invoice.objects.count(), 1)

    def test_currency_label_is_frozen_per_document(self):
        shop = Shop.current()
        shop.currency = "تومان"
        shop.save(update_fields=["currency"])
        previous = self.issue()
        shop.currency = "ریال"
        shop.save(update_fields=["currency"])
        current = self.issue()
        previous_payment, _ = self.settlement(previous, "cash", "500")
        self.assertEqual(previous_payment.currency, previous.currency)
        self.assertEqual(current.currency, "ریال")
        self.assertEqual(balances(self.contact.entries.all()), {
            ("cash", None, "تومان"): D(1500), ("cash", None, "ریال"): D(2000),
        })

    def test_void_reverses_linked_conversion_effects(self):
        invoice = self.issue(purity=self.purity)
        converted = record_batch(
            dict(token=uuid.uuid4(), date=self.date, invoice=invoice, contact=None, account="1",
                 inventory=True, notes=""),
            [dict(source=self.purity, target=Purity.objects.get(value=752), unit=self.gram, weight=D(5))],
            self.user,
        )[0]
        void_invoice(invoice, self.user, "ابطال")
        converted.refresh_from_db()
        self.assertIsNotNone(converted.voided_at)
        self.assertEqual(stock_totals(Movement.objects.all()), {750: D(0), 752: D(0)})
        self.assertEqual(balances(self.contact.entries.all()), {
            ("gold", 750, ""): D(0), ("gold", 752, ""): D(0),
        })

