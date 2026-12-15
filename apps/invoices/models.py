from django.db import models
from apps.core.models import ExactDecimal, Tracked
from apps.gold.calculations import INVOICE_REFERENCE_PURITY, ZERO, convert_weight, exact_arithmetic


class InvoiceType(models.TextChoices):
    SALE = "sale", "فروش"
    PURCHASE = "purchase", "خرید"


class ChargeType(models.Model):
    class Basis(models.TextChoices):
        BASE = "base", "درصد مبلغ پایه"
        PURE = "pure", "درصد ارزش طلای خالص"
        WEIGHT = "weight", "مبلغ به ازای هر گرم"
        RATE = "rate", "درصد نرخ هر گرم"
        RUNNING = "running", "درصد جمع جاری"
        FIXED = "fixed", "مبلغ ثابت"
        GOLD = "gold_752", "درصد وزن معادل عیار مبنا"

    class Category(models.TextChoices):
        LABOR = "labor", "اجرت"
        PROFIT = "profit", "سود"
        FEE = "fee", "کارمزد"
        DISCOUNT = "discount", "تخفیف"
        TAX = "tax", "مالیات"
        CUSTOM = "custom", "سفارشی"

    name = models.CharField("عنوان", max_length=70)
    basis = models.CharField("مبنای محاسبه", max_length=12, choices=Basis.choices)
    category = models.CharField("دسته گزارش", max_length=12, choices=Category.choices)
    subtract = models.BooleanField("کاهنده از مبلغ", default=False)
    order = models.PositiveSmallIntegerField("ترتیب اعمال", default=10)
    active = models.BooleanField("فعال", default=True)

    def __str__(self):
        return self.name


class Invoice(Tracked):
    number = models.CharField(max_length=100, unique=True)
    token = models.UUIDField(unique=True, editable=False)
    request_fingerprint = models.CharField(max_length=64, blank=True, editable=False)
    date = models.DateField()
    kind = models.CharField(max_length=12, choices=InvoiceType.choices)
    contact = models.ForeignKey("contacts.Contact", on_delete=models.PROTECT)
    notes = models.TextField(blank=True)
    contact_snapshot = models.JSONField(default=dict, blank=True)
    shop_snapshot = models.JSONField(default=dict, blank=True)
    total = ExactDecimal()
    scale = models.PositiveSmallIntegerField(default=0)
    rounding = models.CharField(max_length=12, default="half_up")
    currency = models.CharField(max_length=20, default="تومان")
    gold_purity = models.PositiveSmallIntegerField(null=True, blank=True)
    reference_purity = models.PositiveSmallIntegerField(default=INVOICE_REFERENCE_PURITY)
    due = ExactDecimal()
    gold_vat_rate = ExactDecimal(null=True, blank=True)
    voided_on = models.DateField(null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey("auth.User", on_delete=models.PROTECT, null=True, related_name="voided_invoices")
    void_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-date", "-pk"]
        permissions = [("void_invoice", "Can reverse an invoice")]

    def __str__(self):
        return self.number


class Line(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="lines")
    position = models.PositiveIntegerField()
    description = models.CharField(max_length=180)
    item_type = models.CharField(max_length=80, blank=True)
    input_weight = ExactDecimal()
    unit = models.CharField(max_length=50)
    unit_factor = ExactDecimal()
    mithqal_factor = ExactDecimal()
    sot_factor = ExactDecimal()
    grams = ExactDecimal()
    purity = models.PositiveSmallIntegerField()
    gram_price = ExactDecimal()
    base = ExactDecimal()
    total = ExactDecimal()
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["invoice", "position"], name="unique_line_position")]

    @property
    def mithqals(self):
        from apps.gold.calculations import weight_in
        return weight_in(self.grams, self.mithqal_factor)

    @property
    def sots(self):
        from apps.gold.calculations import weight_in
        return weight_in(self.grams, self.sot_factor)

    @property
    def reference_grams(self):
        return convert_weight(self.grams, self.purity, self.invoice.reference_purity)

    @property
    @exact_arithmetic
    def gold_fees(self):
        return sum((charge.gold_grams for charge in self.charges.all()), ZERO)

    @property
    @exact_arithmetic
    def total_reference_grams(self):
        return self.reference_grams + self.gold_fees


class LineCharge(models.Model):
    line = models.ForeignKey(Line, on_delete=models.PROTECT, related_name="charges")
    label = models.CharField(max_length=70)
    category = models.CharField(max_length=12, choices=ChargeType.Category.choices)
    basis = models.CharField(max_length=12, choices=[*ChargeType.Basis.choices, ("gold_vat", "ارزش افزوده اجرت و سود")])
    rate = ExactDecimal()
    total = ExactDecimal()
    gold_grams = ExactDecimal(default=ZERO)
    taxable_amount = ExactDecimal(null=True, blank=True)
    order = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["order", "pk"]

