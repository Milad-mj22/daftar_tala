from django import forms
from apps.core.forms import PositiveNumber
from .models import Unit


class UnitForm(forms.ModelForm):
    grams = PositiveNumber(label="گرم در هر واحد")

    class Meta:
        model = Unit
        fields = ["name", "code", "grams", "active"]

    def clean(self):
        data = super().clean()
        if self.instance.code in {"gram", "sot", "mithqal"} and data.get("code") != self.instance.code:
            self.add_error("code", "شناسه واحد استاندارد قابل تغییر نیست.")
        if data.get("code") == "gram" and data.get("grams") != 1:
            self.add_error("grams", "گرم واحد پایه است و ضریب آن باید ۱ باشد.")
        return data

