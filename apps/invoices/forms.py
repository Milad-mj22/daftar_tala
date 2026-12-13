from decimal import Decimal
from django import forms
from django.urls import reverse
from apps.contacts.models import Contact
from apps.core.forms import DocumentForm, MoneyInput, NumberField, PositiveNumber
from apps.gold.models import Purity
from apps.units.models import Unit
from .models import ChargeType, InvoiceType


class InvoiceForm(DocumentForm):
    kind = forms.ChoiceField(label="نوع فاکتور", choices=InvoiceType.choices)
    contact = forms.ModelChoiceField(label="طرف حساب", queryset=Contact.objects.filter(active=True).order_by("name"))
    gold_purity = forms.ModelChoiceField(label="عیار تعهد طلایی", queryset=Purity.objects.filter(active=True),
                                         required=False, empty_label="فاکتور با تعهد پولی")
    gold_vat = forms.BooleanField(label="محاسبه ارزش افزوده فروش مصنوعات طلا", required=False,
                                  widget=forms.CheckboxInput(attrs={"data-gold-vat": ""}))
    notes = forms.CharField(label="توضیحات فاکتور", required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].widget.attrs["data-jalali-calendar"] = reverse("invoice_calendar")
        self.fields["gold_vat"].help_text = "در فروش با تعهد پولی، فقط روی اجرت ساخت، سود و حق‌العمل اعمال می‌شود."

    def clean(self):
        data = super().clean()
        if data.get("gold_vat"):
            if data.get("kind") != InvoiceType.SALE or data.get("gold_purity"):
                self.add_error("gold_vat", "ارزش افزوده مصنوعات طلا را در فاکتور فروش با تعهد پولی فعال کنید.")
            elif not self.fiscal_year or self.fiscal_year.gold_vat_rate is None:
                self.add_error("gold_vat", "در تنظیمات سال مالی برای ارزش افزوده نرخ تعیین کنید.")
            else:
                data["gold_vat_rate"] = self.fiscal_year.gold_vat_rate
        return data


class LineForm(forms.Form):
    description = forms.CharField(label="شرح کالا", max_length=180)
    item_type = forms.CharField(label="نوع کالا", max_length=80, required=False)
    weight = PositiveNumber(label="وزن")
    unit = forms.ModelChoiceField(label="واحد وزن", queryset=Unit.objects.filter(active=True))
    purity = forms.ModelChoiceField(label="عیار", queryset=Purity.objects.filter(active=True),
                                    widget=forms.Select(attrs={"data-invoice-purity": ""}))
    gram_price = NumberField(label="نرخ هر گرم", min_value=Decimal(0), initial=0, required=False, widget=MoneyInput())
    notes = forms.CharField(label="توضیحات ردیف", required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        unit = Unit.objects.filter(code="gram", active=True).first()
        self.fields["unit"].initial = unit.pk if unit else None


class LinePreviewForm(LineForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("description", "item_type", "notes"):
            del self.fields[field]
        self.fields["purity"].required = False


class ChargeSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if hasattr(value, "instance") and value.instance.basis == ChargeType.Basis.GOLD:
            option["attrs"]["data-gold-sign"] = "-1" if value.instance.subtract else "1"
        if hasattr(value, "instance") and value.instance.basis in {ChargeType.Basis.FIXED, ChargeType.Basis.WEIGHT}:
            option["attrs"]["data-charge-money"] = ""
        return option


class ChargeForm(forms.Form):
    type = forms.ModelChoiceField(label="نوع درصد یا مبلغ", queryset=ChargeType.objects.filter(active=True).order_by("order"),
                                  widget=ChargeSelect)
    rate = NumberField(label="درصد / نرخ", min_value=Decimal(0), widget=MoneyInput("charge"))


Lines = forms.formset_factory(LineForm, extra=0, can_delete=True, min_num=1, validate_min=True,
                              max_num=2000, validate_max=True, absolute_max=2000)
Charges = forms.formset_factory(ChargeForm, extra=0, can_delete=True, max_num=100, validate_max=True)


def add_invoice_form_row(data, target):
    """Keep the posted draft intact while adding an empty row without JavaScript."""
    data = data.copy()
    try:
        line_count = int(data["lines-TOTAL_FORMS"])
        if not 1 <= line_count <= Lines.max_num:
            raise ValueError
        if target == "lines":
            if line_count >= Lines.max_num:
                return data, "تعداد کالاها به سقف مجاز این فاکتور رسیده است."
            data["lines-TOTAL_FORMS"] = str(line_count + 1)
            defaults = LineForm().fields
            for name in ("unit", "gram_price"):
                if defaults[name].initial is not None:
                    data[f"lines-{line_count}-{name}"] = str(defaults[name].initial)
            data[f"charges-{line_count}-TOTAL_FORMS"] = "0"
            data[f"charges-{line_count}-INITIAL_FORMS"] = "0"
            return data, ""

        section, _, index = target.partition("-")
        if (section != "charges" or not index.isascii() or not index.isdecimal()
                or len(index) > 4 or int(index) >= line_count
                or data.get(f"lines-{index}-DELETE")):
            raise ValueError
        field = f"charges-{int(index)}-TOTAL_FORMS"
        count = int(data[field])
        if not 0 <= count <= Charges.max_num:
            raise ValueError
        if count == Charges.max_num:
            return data, "تعداد اجرت‌ها و درصدهای این کالا به سقف مجاز رسیده است."
        data[field] = str(count + 1)
        return data, ""
    except (KeyError, ValueError):
        return data, "ردیف فاکتور معتبر نیست. اطلاعات فرم را بررسی کنید."

