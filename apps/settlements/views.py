from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.forms import DateRange, ReasonForm
from apps.invoices.models import Invoice
from apps.invoices.services import invoice_summary
from .forms import SettlementForm, Settlements
from .models import Instrument, Settlement
from .services import record_settlement, reverse_settlement


@permission_required("settlements.view_settlement", raise_exception=True)
def settlements(request):
    records = request.fiscal_year.scope(Settlement.objects.select_related("invoice", "contact"))
    filters = DateRange(request.GET)
    kind = request.GET.get("kind")
    if kind in Instrument.values:
        records = records.filter(instrument=kind)
    if filters.is_valid():
        if filters.cleaned_data["start"]:
            records = records.filter(date__gte=filters.cleaned_data["start"])
        if filters.cleaned_data["end"]:
            records = records.filter(date__lte=filters.cleaned_data["end"])
    return render(request, "settlements.html", {"title": "تسویه‌ها", "records": records, "filters": filters,
                                               "instruments": Instrument.choices})


@permission_required("settlements.add_settlement", raise_exception=True)
def new_settlement(request, pk=None):
    year = request.fiscal_year
    invoice = get_object_or_404(year.scope(Invoice.objects.all()), pk=pk, voided_at__isnull=True) if pk else None
    data = request.POST if request.method == "POST" else None
    if invoice:
        from django.core.exceptions import PermissionDenied
        if not request.user.has_perm("invoices.view_invoice"):
            raise PermissionDenied
        formset = Settlements(data, prefix="payments", form_kwargs={"invoice": invoice, "fiscal_year": year})
        if request.method == "POST" and formset.is_valid():
            current = None
            try:
                with transaction.atomic():
                    for current in formset.forms:
                        if current.cleaned_data and not current.cleaned_data.get("DELETE"):
                            record_settlement(current.cleaned_data, request.user, invoice, year)
            except ValidationError as error:
                if current is None:
                    raise
                current.add_error(None, error)
            else:
                messages.success(request, "سندهای تسویه ثبت شدند.")
                return redirect("invoice", pk=invoice.pk)
        return render(request, "batch_form.html", {
            "title": "تسویه فاکتور", "formset": formset, "add_label": "افزودن روش تسویه",
            "invoice": invoice, "remaining": invoice_summary(invoice)["remaining"],
        })
    form = SettlementForm(data, fiscal_year=year, initial={"contact": request.GET.get("contact")})
    if request.method == "POST" and form.is_valid():
        try:
            record = record_settlement(form.cleaned_data, request.user, fiscal_year=year)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "سند تسویه ثبت شد.")
            return redirect("settlement", pk=record.pk)
    return render(request, "simple_form.html", {"title": "دریافت یا پرداخت مستقل", "form": form,
                                               "settlement_form": True})


@permission_required("settlements.view_settlement", raise_exception=True)
def settlement(request, pk):
    record = get_object_or_404(request.fiscal_year.scope(Settlement.objects.select_related("contact", "invoice", "created_by")), pk=pk)
    return render(request, "settlement.html", {"title": "جزئیات تسویه", "record": record, "reason": ReasonForm()})


@permission_required("settlements.void_settlement", raise_exception=True)
@require_POST
def cancel_settlement(request, pk):
    record = get_object_or_404(request.fiscal_year.scope(Settlement.objects.all()), pk=pk)
    form = ReasonForm(request.POST)
    if form.is_valid():
        reverse_settlement(record, request.user, form.cleaned_data["reason"], request.fiscal_year.work_date(timezone.localdate()))
        messages.success(request, "تسویه با سند معکوس ابطال شد.")
    else:
        messages.error(request, "دلیل ابطال الزامی است.")
    return redirect("settlement", pk=pk)

