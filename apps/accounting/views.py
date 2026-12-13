from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from apps.contacts.models import Contact
from apps.core.audit import audit
from apps.core.fiscal import validate_fiscal_write
from apps.core.models import Shop
from apps.settlements.models import Instrument
from .forms import AdjustmentForm
from .models import Entry


@permission_required("accounting.view_entry", raise_exception=True)
def entry(request, pk):
    entries = Entry.objects.select_related("created_by", "invoice", "settlement", "conversion", "contact")
    record = get_object_or_404(request.fiscal_year.scope(entries), pk=pk)
    return render(request, "entry.html", {"title": "جزئیات سند حساب", "record": record})


@permission_required("accounting.add_entry", raise_exception=True)
def adjustment(request, pk):
    contact = get_object_or_404(Contact, pk=pk)
    form = AdjustmentForm(request.POST or None, fiscal_year=request.fiscal_year)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        purity = data["purity"].value if data["instrument"] == Instrument.GOLD else None
        try:
            with transaction.atomic():
                validate_fiscal_write(request.fiscal_year, data["date"])
                record, created = Entry.objects.get_or_create(token=data["token"], defaults={
                    "date": data["date"], "kind": Entry.Kind.ADJUSTMENT, "instrument": data["instrument"],
                    "purity": purity, "amount": data["amount"], "notes": data["notes"], "contact": contact,
                    "currency": Shop.current().currency if data["instrument"] == Instrument.CASH else "",
                    "created_by": request.user,
                })
                if created:
                    audit(request.user, record, "اصلاح حساب", record.notes)
        except ValidationError as error:
            form.add_error("date", error)
        else:
            messages.success(request, "سند اصلاح حساب ثبت شد.")
            return redirect("contact", pk=pk)
    return render(request, "simple_form.html", {"title": f"اصلاح حساب {contact.name}", "form": form,
                                              "note": "مقدار مثبت، بدهکاری طرف حساب را افزایش می‌دهد. مقدار منفی، بستانکاری را افزایش می‌دهد."})

