from django import forms
from apps.core.forms import DocumentForm, MoneyInput, NumberField, PositiveNumber
from apps.gold.models import Purity
from apps.units.models import Unit
from .models import Movement


class MovementCostForm(forms.Form):
    cost_amount = NumberField(label="بهای تمام‌شده کل ورود", min_value=0, required=False, widget=MoneyInput(),
                              help_text="مبلغ کل این وزن را وارد کنید. مقدار خالی یعنی بهای ورود نامشخص است.")


class MovementForm(DocumentForm, MovementCostForm):
    kind = forms.ChoiceField(label="نوع سند", choices=Movement.Kind.choices[:4])
    purity = forms.ModelChoiceField(label="عیار", queryset=Purity.objects.filter(active=True))
    unit = forms.ModelChoiceField(label="واحد", queryset=Unit.objects.filter(active=True))
    weight = PositiveNumber(label="مقدار وزن")
    decrease = forms.BooleanField(label="اصلاح کاهشی", required=False)
    notes = forms.CharField(label="شرح یا شماره سند مرجع", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))

    def clean(self):
        data = super().clean()
        if data.get("cost_amount") is not None and (
            data.get("kind") == Movement.Kind.OUT
            or (data.get("kind") == Movement.Kind.ADJUSTMENT and data.get("decrease"))
        ):
            self.add_error("cost_amount", "بهای تمام‌شده فقط برای ورود طلا ثبت می‌شود.")
        return data


class QuoteForm(forms.Form):
    purity = forms.ModelChoiceField(label="عیار", queryset=Purity.objects.filter(active=True))
    gram_price = PositiveNumber(label="ارزش هر گرم", widget=MoneyInput())

