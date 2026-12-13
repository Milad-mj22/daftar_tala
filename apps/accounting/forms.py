from django import forms
from apps.core.forms import DateRange, DocumentForm, MoneyInput, NumberField
from apps.gold.models import Purity
from apps.invoices.models import InvoiceType
from apps.settlements.models import Instrument, Settlement
from .models import Entry


class LedgerFilter(DateRange):
    kind = forms.ChoiceField(label="نوع تراکنش", required=False, choices=[("", "همه"), *Entry.Kind.choices])
    invoice_kind = forms.ChoiceField(label="نوع فاکتور", required=False, choices=[("", "همه"), *InvoiceType.choices])
    method = forms.ChoiceField(label="روش تسویه", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = Settlement.objects.order_by("method").values_list("method", flat=True).distinct()
        self.fields["method"].choices = [("", "همه"), *((name, name) for name in names)]


class AdjustmentForm(DocumentForm):
    instrument = forms.ChoiceField(label="حساب", choices=Instrument.choices,
                                   widget=forms.Select(attrs={"data-money-instrument": ""}))
    purity = forms.ModelChoiceField(label="عیار", queryset=Purity.objects.filter(active=True), required=False)
    amount = NumberField(label="مقدار اصلاح با علامت", widget=MoneyInput("instrument"))
    notes = forms.CharField(label="دلیل اصلاح", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))

    def clean(self):
        data = super().clean()
        if data.get("instrument") == Instrument.GOLD and not data.get("purity"):
            self.add_error("purity", "عیار حساب طلایی را تعیین کنید.")
        if data.get("amount") == 0:
            self.add_error("amount", "مقدار اصلاح باید غیرصفر باشد.")
        return data

