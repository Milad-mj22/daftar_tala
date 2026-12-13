import string
import uuid
from decimal import Decimal
import jdatetime
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import Shop
from .money import grouped_money

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫", "01234567890123456789.")
JALALI_MIN_YEAR = 1200
JALALI_MAX_YEAR = 1600


class JalaliField(forms.Field):
    default_error_messages = {"invalid": "تاریخ شمسی را مانند ۱۴۰۵/۰۹/۲۱ وارد کنید."}
    widget = forms.TextInput(attrs={"placeholder": "۱۴۰۵/۰۹/۲۱", "inputmode": "numeric", "dir": "ltr"})

    def to_python(self, value):
        if not value:
            return None
        try:
            year, month, day = map(int, str(value).strip().translate(DIGITS).replace("-", "/").split("/"))
            if not JALALI_MIN_YEAR <= year <= JALALI_MAX_YEAR:
                raise ValueError
            return jdatetime.date(year, month, day).togregorian()
        except (ValueError, TypeError):
            raise ValidationError(self.error_messages["invalid"], code="invalid")


class NumberField(forms.DecimalField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_digits", 24)
        kwargs.setdefault("decimal_places", 12)
        kwargs.setdefault("widget", forms.TextInput(attrs={"inputmode": "decimal", "dir": "ltr"}))
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        if isinstance(value, str):
            value = value.translate(DIGITS).replace("٬", "").replace(",", "")
        return super().to_python(value)


class PositiveNumber(NumberField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("min_value", Decimal("0.000000000001"))
        super().__init__(*args, **kwargs)


class MoneyInput(forms.TextInput):
    def __init__(self, kind="money"):
        super().__init__(attrs={"inputmode": "decimal", "dir": "ltr", "data-money-input": kind})

    def format_value(self, value):
        if isinstance(value, (Decimal, int)) and self.attrs["data-money-input"] == "money":
            return grouped_money(value)
        return super().format_value(value)


def today_jalali():
    return jdatetime.date.fromgregorian(date=timezone.localdate()).strftime("%Y/%m/%d")


class DatedForm(forms.Form):
    date = JalaliField(label="تاریخ سند", initial=today_jalali)

    def __init__(self, *args, fiscal_year=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fiscal_year = fiscal_year
        if fiscal_year:
            date = fiscal_year.work_date(timezone.localdate())
            self.initial.setdefault("date", jdatetime.date.fromgregorian(date=date).strftime("%Y/%m/%d"))

    def clean_date(self):
        date = self.cleaned_data["date"]
        if self.fiscal_year and not self.fiscal_year.contains(date):
            raise ValidationError("تاریخ سند باید در محدوده سال مالی انتخاب‌شده باشد.")
        return date


class DocumentForm(DatedForm):
    token = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)


class ReasonForm(forms.Form):
    reason = forms.CharField(label="دلیل ابطال", max_length=1000, widget=forms.Textarea(attrs={"rows": 2}))


class DateRange(forms.Form):
    start = JalaliField(label="از تاریخ", required=False)
    end = JalaliField(label="تا تاریخ", required=False)

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            self.add_error("end", "تاریخ پایان باید بعد از تاریخ شروع باشد.")
        return data


class ShopForm(forms.ModelForm):
    weight_places = forms.IntegerField(label="اعشار نمایش وزن", min_value=0, max_value=12)
    money_places = forms.IntegerField(label="اعشار مبلغ", min_value=0, max_value=6)

    class Meta:
        model = Shop
        fields = ["name", "logo", "phone", "address", "currency", "weight_places", "money_places",
                  "rounding", "number_template", "paper"]
        widgets = {"address": forms.Textarea(attrs={"rows": 2})}

    def clean_number_template(self):
        value = self.cleaned_data["number_template"]
        try:
            fields = list(string.Formatter().parse(value))
            for _, field, spec, conversion in fields:
                if field is not None and (field not in {"prefix", "year", "seq"} or conversion
                                          or spec not in {"", "d", "03d", "04d", "05d", "06d", "07d", "08d"}):
                    raise ValueError
            if "seq" not in {field for _, field, _, _ in fields}:
                raise ValueError
            if len(value.format(prefix="F", year=1500, seq=12345678)) > 100:
                raise ValueError
        except ValueError:
            raise ValidationError("از {prefix}، {year} و {seq:05d} استفاده کنید. درج شماره ترتیبی الزامی است.")
        return value

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if getattr(logo, "size", 0) > 2_000_000:
            raise ValidationError("اندازه لوگو باید کمتر از ۲ مگابایت باشد.")
        return logo

