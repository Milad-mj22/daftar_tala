from django import forms
from apps.contacts.models import Contact
from apps.core.forms import DocumentForm, PositiveNumber
from apps.gold.models import Purity
from apps.invoices.models import Invoice
from apps.units.models import Unit


class ConversionHeader(DocumentForm):
    contact = forms.ModelChoiceField(label="طرف حساب", queryset=Contact.objects.filter(active=True), required=False)
    invoice = forms.ModelChoiceField(label="فاکتور مرتبط", queryset=Invoice.objects.filter(voided_at__isnull=True),
                                     required=False)
    inventory = forms.BooleanField(label="ثبت ورود و خروج در موجودی", required=False)
    account = forms.ChoiceField(label="انتقال مانده دفتر حساب", choices=[
        ("0", "فقط تاریخچه تبدیل"), ("1", "انتقال مانده بدهکار به عیار مقصد"), ("-1", "انتقال مانده بستانکار به عیار مقصد"),
    ])
    notes = forms.CharField(label="توضیحات", required=False, widget=forms.Textarea(attrs={"rows": 2}))


class ConversionRow(forms.Form):
    weight = PositiveNumber(label="وزن ورودی")
    unit = forms.ModelChoiceField(label="واحد وزن", queryset=Unit.objects.filter(active=True))
    source = forms.ModelChoiceField(label="عیار مبدأ", queryset=Purity.objects.filter(active=True))
    target = forms.ModelChoiceField(label="عیار مقصد", queryset=Purity.objects.filter(active=True))


Conversions = forms.formset_factory(ConversionRow, extra=0, min_num=1, validate_min=True, can_delete=True,
                                    max_num=500, validate_max=True)

