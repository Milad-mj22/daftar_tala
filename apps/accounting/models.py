from django.db import models
from apps.core.models import ExactDecimal, Tracked
from apps.settlements.models import Instrument


class Entry(Tracked):
    class Kind(models.TextChoices):
        OPENING = "opening", "افتتاحیه سال مالی"
        INVOICE = "invoice", "صدور فاکتور"
        SETTLEMENT = "settlement", "تسویه"
        EXCHANGE = "exchange", "تسعیر تسویه"
        CONVERSION = "conversion", "تبدیل عیار"
        ADJUSTMENT = "adjustment", "اصلاح حساب"
        REVERSAL = "reversal", "سند معکوس"

    contact = models.ForeignKey("contacts.Contact", on_delete=models.PROTECT, related_name="entries")
    invoice = models.ForeignKey("invoices.Invoice", null=True, on_delete=models.PROTECT, related_name="entries")
    settlement = models.ForeignKey("settlements.Settlement", null=True, on_delete=models.PROTECT, related_name="entries")
    conversion = models.ForeignKey("conversions.Conversion", null=True, on_delete=models.PROTECT)
    reversal_of = models.OneToOneField("self", null=True, on_delete=models.PROTECT, related_name="reversal")
    token = models.UUIDField(null=True, unique=True)
    date = models.DateField(db_index=True)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    instrument = models.CharField(max_length=8, choices=Instrument.choices)
    currency = models.CharField(max_length=20, blank=True)
    purity = models.PositiveSmallIntegerField(null=True)
    amount = ExactDecimal()
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-date", "-pk"]
        indexes = [models.Index(fields=["contact", "instrument", "purity"])]

