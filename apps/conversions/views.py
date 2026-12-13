from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from .forms import ConversionHeader, Conversions
from .models import Conversion
from .services import record_batch


@permission_required("conversions.view_conversion", raise_exception=True)
def conversions(request):
    records = request.fiscal_year.scope(Conversion.objects.select_related("contact", "invoice", "created_by"))
    return render(request, "conversions.html", {"title": "تبدیل عیار", "records": records})


@permission_required("conversions.add_conversion", raise_exception=True)
def new_conversion(request):
    data = request.POST if request.method == "POST" else None
    form = ConversionHeader(data, fiscal_year=request.fiscal_year, initial={"account": "0"})
    form.fields["invoice"].queryset = request.fiscal_year.scope(form.fields["invoice"].queryset)
    formset = Conversions(data, prefix="rows")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        try:
            records = record_batch(form.cleaned_data, [row for row in formset.cleaned_data if row and not row.get("DELETE")],
                                   request.user, request.fiscal_year)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, f"{len(records)} تبدیل ثبت شد.")
            return redirect("conversions")
    return render(request, "batch_form.html", {"title": "ثبت تبدیل عیار", "form": form, "formset": formset,
                                              "add_label": "افزودن تبدیل", "weight_preview": True})

