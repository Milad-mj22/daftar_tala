from django import forms
from apps.core.forms import DocumentForm, MoneyInput, PositiveNumber
from apps.gold.models import Purity
from apps.units.models import Unit
from .models import Movement


class MovementForm(DocumentForm):
    kind = forms.ChoiceField(label="نوع سند", choices=Movement.Kind.choices[:4])
    purity = forms.ModelChoiceField(label="عیار", queryset=Purity.objects.filter(active=True))
    unit = forms.ModelChoiceField(label="واحد", queryset=Unit.objects.filter(active=True))
    weight = PositiveNumber(label="مقدار وزن")
    decrease = forms.BooleanField(label="اصلاح کاهشی", required=False)
    notes = forms.CharField(label="شرح یا شماره سند مرجع", max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))


class QuoteForm(forms.Form):
    purity = forms.ModelChoiceField(label="عیار", queryset=Purity.objects.filter(active=True))
    gram_price = PositiveNumber(label="ارزش هر گرم", widget=MoneyInput())

