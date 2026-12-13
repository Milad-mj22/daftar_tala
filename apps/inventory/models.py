from django.db import models
from apps.core.models import ExactDecimal, Tracked


class Movement(Tracked):
    class Kind(models.TextChoices):
        INITIAL = "initial", "موجودی اولیه"
        IN = "in", "ورود"
        OUT = "out", "خروج"
        ADJUSTMENT = "adjustment", "اصلاح موجودی"
        INVOICE = "invoice", "فاکتور"
        SETTLEMENT = "settlement", "تسویه"
        CONVERSION = "conversion", "تبدیل عیار"
        REVERSAL = "reversal", "سند معکوس"

    date = models.DateField(db_index=True)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    purity = models.PositiveSmallIntegerField()
    grams = ExactDecimal()
    notes = models.TextField(blank=True)
    token = models.UUIDField(null=True, unique=True)
    invoice = models.ForeignKey("invoices.Invoice", null=True, on_delete=models.PROTECT, related_name="movements")
    settlement = models.ForeignKey("settlements.Settlement", null=True, on_delete=models.PROTECT,
                                   related_name="movements")
    conversion = models.ForeignKey("conversions.Conversion", null=True, on_delete=models.PROTECT)
    reversal_of = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="reversal")

    class Meta:
        ordering = ["-date", "-pk"]


class StockQuote(Tracked):
    purity = models.PositiveSmallIntegerField(unique=True)
    gram_price = ExactDecimal()
    currency = models.CharField(max_length=20, default="تومان")

