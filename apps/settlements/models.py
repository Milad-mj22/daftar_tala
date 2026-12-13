from django.db import models
from apps.core.models import ExactDecimal, Tracked


class Instrument(models.TextChoices):
    CASH = "cash", "وجه"
    USD = "usd", "دلار"
    GOLD = "gold", "طلا"


class Method(models.Model):
    name = models.CharField("عنوان روش", max_length=70)
    instrument = models.CharField("نوع تسویه", max_length=8, choices=Instrument.choices)
    active = models.BooleanField("فعال", default=True)

    def __str__(self):
        return self.name


class Settlement(Tracked):
    class Direction(models.TextChoices):
        RECEIVE = "receive", "دریافت"
        PAY = "pay", "پرداخت"

    token = models.UUIDField(unique=True, editable=False)
    contact = models.ForeignKey("contacts.Contact", on_delete=models.PROTECT)
    invoice = models.ForeignKey("invoices.Invoice", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="settlements")
    date = models.DateField()
    direction = models.CharField(max_length=8, choices=Direction.choices)
    method = models.CharField(max_length=70)
    instrument = models.CharField(max_length=8, choices=Instrument.choices)
    currency = models.CharField(max_length=20, default="تومان")
    amount = ExactDecimal()
    unit = models.CharField(max_length=50, blank=True)
    unit_factor = ExactDecimal(null=True)
    grams = ExactDecimal(null=True)
    purity = models.PositiveSmallIntegerField(null=True)
    usd_rate = ExactDecimal(null=True)
    gold_rate = ExactDecimal(null=True)
    cash_value = ExactDecimal(null=True)
    applied = ExactDecimal()
    notes = models.TextField(blank=True)
    voided_at = models.DateTimeField(null=True)
    voided_on = models.DateField(null=True, blank=True)
    voided_by = models.ForeignKey("auth.User", on_delete=models.PROTECT, null=True, related_name="voided_settlements")
    void_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-date", "-pk"]
        permissions = [("void_settlement", "Can reverse a settlement")]

