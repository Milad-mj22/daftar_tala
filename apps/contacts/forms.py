from django import forms
from .models import Contact, Role
from apps.core.forms import DIGITS


class ContactForm(forms.ModelForm):
    roles = forms.MultipleChoiceField(label="نقش‌ها", choices=Role.choices, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Contact
        fields = ["name", "phone", "national_id", "roles", "address", "notes", "active"]
        widgets = {name: forms.Textarea(attrs={"rows": 2}) for name in ("address", "notes")}

    def clean_national_id(self):
        national_id = self.cleaned_data["national_id"].translate(DIGITS)
        if national_id and (len(national_id) != 10 or not national_id.isascii() or not national_id.isdigit()):
            raise forms.ValidationError("کد ملی باید ۱۰ رقم باشد.")
        return national_id

