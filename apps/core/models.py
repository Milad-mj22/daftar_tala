from decimal import Decimal
from django import forms
from django.core.validators import DecimalValidator
from django.db import models
from django.conf import settings
from .branding import APP_NAME


class ExactDecimal(models.CharField):
    """Persist canonical decimal strings, keeping SQLite's numeric affinity out of the ledger."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_length", 60)
        super().__init__(*args, **kwargs)
        self.validators[-1] = DecimalValidator(40, 18)

    def to_python(self, value):
        return None if value is None else Decimal(value)

    def from_db_value(self, value, expression, connection):
        return self.to_python(value)

    def get_prep_value(self, value):
        if value is None:
            return None
        return format(Decimal(value), "f")

    def formfield(self, **kwargs):
        return models.Field.formfield(
            self, form_class=forms.DecimalField, max_digits=40, decimal_places=18, **kwargs
        )


class Tracked(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True,
                                   related_name="+", verbose_name="کاربر ثبت‌کننده")

    class Meta:
        abstract = True


class Shop(models.Model):
    name = models.CharField("نام فروشگاه", max_length=100, default=APP_NAME)
    phone = models.CharField("تلفن فروشگاه", max_length=40, blank=True)
    address = models.TextField("آدرس فروشگاه", blank=True)
    logo = models.ImageField("لوگوی فروشگاه", upload_to="logos/", blank=True)
    currency = models.CharField("عنوان واحد پول پایه", max_length=20, default="ریال")
    weight_places = models.PositiveSmallIntegerField("اعشار نمایش وزن", default=3)
    money_places = models.PositiveSmallIntegerField("اعشار مبلغ", default=0)
    rounding = models.CharField("روش گرد کردن", max_length=12, default="half_up", choices=[
        ("half_up", "نزدیک‌ترین، نیم به بالا"), ("half_even", "نزدیک‌ترین، نیم به زوج"), ("down", "به سمت صفر"),
    ])
    number_template = models.CharField("قالب شماره فاکتور", max_length=50, default="{prefix}-{year}-{seq:05d}",
                                       help_text="پیشوند نوع، سال شمسی و شماره ترتیبی با {prefix}، {year} و {seq}")
    next_number = models.PositiveBigIntegerField(default=1)
    paper = models.CharField("اندازه پیش‌فرض چاپ", max_length=2, choices=[("A4", "A4"), ("A5", "A5")], default="A4")

    @classmethod
    def current(cls):
        return cls.objects.get(pk=1)


class Audit(Tracked):
    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=40)
    object_id = models.PositiveBigIntegerField()
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["-pk"]


class FiscalYear(Tracked):
    name = models.CharField(max_length=100)
    starts_on = models.DateField(unique=True)
    ends_on = models.DateField(null=True, blank=True)
    source = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True)
    transfers = models.JSONField(default=list, blank=True)
    gold_vat_rate = ExactDecimal(null=True, blank=True)

    class Meta:
        ordering = ["-starts_on"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ends_on__isnull=True) | models.Q(ends_on__gte=models.F("starts_on")),
                name="fiscal_year_valid_dates",
            ),
        ]

    def __str__(self):
        return self.name

    def scope(self, queryset):
        queryset = queryset.filter(date__gte=self.starts_on)
        return queryset.filter(date__lte=self.ends_on) if self.ends_on else queryset

    def contains(self, date):
        return self.starts_on <= date and (self.ends_on is None or date <= self.ends_on)

    def work_date(self, date):
        return max(self.starts_on, min(date, self.ends_on)) if self.ends_on else max(self.starts_on, date)


class SharedDocument(Tracked):
    token_digest = models.CharField(max_length=64, unique=True, editable=False)
    title = models.CharField(max_length=200)
    html = models.TextField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-pk"]

