from django import forms
from apps.contacts.models import Contact
from apps.core.forms import DocumentForm, MoneyInput, PositiveNumber
from apps.gold.models import Purity
from apps.units.models import Unit
from .models import Instrument, Method, Settlement


class MethodSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if hasattr(value, "instance"):
            option["attrs"]["data-instrument"] = value.instance.instrument
        return option


class SettlementForm(DocumentForm):
    contact = forms.ModelChoiceField(label="طرف حساب", queryset=Contact.objects.filter(active=True).order_by("name"))
    direction = forms.ChoiceField(label="جهت تراکنش", choices=Settlement.Direction.choices)
    method = forms.ModelChoiceField(label="روش تسویه", queryset=Method.objects.filter(active=True),
                                    widget=MethodSelect(attrs={"data-settlement-method": ""}))
    amount = PositiveNumber(label="مبلغ یا مقدار", widget=MoneyInput("settlement"))
    usd_rate = PositiveNumber(label="نرخ هر دلار به واحد پول پایه", required=False, widget=MoneyInput())
    gold_rate = PositiveNumber(label="نرخ هر گرم طلا به واحد پول پایه", required=False, widget=MoneyInput())
    unit = forms.ModelChoiceField(label="واحد وزن طلا", queryset=Unit.objects.filter(active=True), required=False)
    purity = forms.ModelChoiceField(label="عیار طلای مبادله‌شده", queryset=Purity.objects.filter(active=True), required=False)
    notes = forms.CharField(label="توضیحات", required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *args, invoice=None, **kwargs):
        self.invoice = invoice
        super().__init__(*args, **kwargs)
        if invoice:
            del self.fields["contact"]
            del self.fields["direction"]
            if invoice.gold_purity:
                self.fields["gold_rate"].label = f"نرخ هر گرم طلای {invoice.gold_purity} به واحد پول پایه"
            else:
                self.fields["gold_rate"].help_text = "نرخ بر اساس عیار طلای مبادله‌شده وارد شود."

    def clean(self):
        data = super().clean()
        method = data.get("method")
        if not method:
            return data
        instrument = method.instrument
        if instrument == Instrument.USD and not data.get("usd_rate"):
            self.add_error("usd_rate", "نرخ دلار الزامی است.")
        if instrument == Instrument.GOLD:
            for field in ("unit", "purity"):
                if not data.get(field):
                    self.add_error(field, "برای تسویه طلا الزامی است.")
        if self.invoice and ((instrument == Instrument.GOLD) != bool(self.invoice.gold_purity)) and not data.get("gold_rate"):
            self.add_error("gold_rate", "برای تبدیل وجه و طلا الزامی است.")
        if self.invoice and data.get("date") and data["date"] < self.invoice.date:
            self.add_error("date", "تاریخ تسویه قبل از تاریخ فاکتور است.")
        return data


Settlements = forms.formset_factory(SettlementForm, extra=0, min_num=1, validate_min=True,
                                    can_delete=True, max_num=100, validate_max=True)

