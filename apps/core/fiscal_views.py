from decimal import Decimal
import logging

import jdatetime
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, OperationalError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from .audit import audit
from .fiscal import TRANSFER_CHOICES, create_year
from .forms import JalaliField, NumberField
from .models import FiscalYear

logger = logging.getLogger(__name__)


class FiscalYearSettings(forms.Form):
    name = forms.CharField(label="نام سال مالی", max_length=100)
    gold_vat_rate = NumberField(label="درصد ارزش افزوده مصنوعات طلا", required=False, min_value=Decimal(0),
                                max_value=Decimal(100), decimal_places=4,
                                help_text="نرخ اعلام‌شده برای فروش مصنوعات طلا در سال ۱۴۰۵ برابر ۱۰ درصد است.")


class FiscalYearForm(FiscalYearSettings):
    starts_on = JalaliField(label="تاریخ شروع")
    ends_on = JalaliField(label="تاریخ پایان", required=False, help_text="می‌توانید هنگام ایجاد سال بعد پایان را تعیین کنید.")
    source = forms.ModelChoiceField(label="سال مالی مبدأ", queryset=FiscalYear.objects.all(), required=False)
    transfers = forms.MultipleChoiceField(label="انتقال مانده افتتاحیه", choices=TRANSFER_CHOICES, required=False,
                                          widget=forms.CheckboxSelectMultiple)
    field_order = ["name", "starts_on", "ends_on", "source", "transfers", "gold_vat_rate"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("starts_on", "ends_on"):
            self.fields[field].widget.attrs["data-jalali-calendar"] = reverse("invoice_calendar")

    def clean(self):
        data = super().clean()
        start, end = data.get("starts_on"), data.get("ends_on")
        if start and end and end < start:
            self.add_error("ends_on", "تاریخ پایان نمی‌تواند قبل از شروع باشد.")
        if data.get("transfers") and not data.get("source"):
            self.add_error("source", "برای انتقال، سال مالی مبدأ را انتخاب کنید.")
        if not data.get("transfers"):
            data["source"] = None
        if start and data.get("gold_vat_rate") is None and jdatetime.date.fromgregorian(date=start).year == 1405:
            data["gold_vat_rate"] = Decimal(10)
        return data


def fiscal_years(request):
    return render(request, "fiscal_years.html", {
        "title": "سال‌های مالی", "years": FiscalYear.objects.select_related("source"), "transfer_choices": TRANSFER_CHOICES,
    })


@require_POST
def select_fiscal_year(request, pk):
    year = get_object_or_404(FiscalYear, pk=pk)
    request.session["fiscal_year"] = year.pk
    messages.success(request, f"سال مالی «{year.name}» انتخاب شد.")
    return redirect("dashboard")


@permission_required("core.add_fiscalyear", raise_exception=True)
@require_http_methods(["GET", "POST"])
def new_fiscal_year(request):
    form = FiscalYearForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            year = create_year(form.cleaned_data, request.user)
        except ValidationError as error:
            form.add_error(None, error)
        except IntegrityError:
            logger.exception("Could not save fiscal year")
            form.add_error(None, "سال مالی ذخیره نشد. تاریخ شروع و پایان را بررسی کنید و دوباره تلاش کنید.")
        except OperationalError:
            logger.exception("Fiscal year database operation failed")
            form.add_error(None, "ذخیره سال مالی به‌دلیل اختلال موقت پایگاه داده انجام نشد. دوباره تلاش کنید.")
        else:
            request.session["fiscal_year"] = year.pk
            result = f"سال مالی «{year.name}» ایجاد و فعال شد."
            if year.transfers:
                result += " مانده‌های انتخاب‌شده به افتتاحیه منتقل شدند."
            messages.success(request, result, extra_tags="fiscal-year-created")
            return redirect("fiscal_years")
    return render(request, "fiscal_year_form.html", {"title": "سال مالی جدید", "form": form})


@permission_required("core.change_fiscalyear", raise_exception=True)
def edit_fiscal_year(request, pk):
    year = get_object_or_404(FiscalYear, pk=pk)
    form = FiscalYearSettings(request.POST if request.method == "POST" else None,
                              initial={"name": year.name, "gold_vat_rate": year.gold_vat_rate})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            for field, value in form.cleaned_data.items():
                setattr(year, field, value)
            year.save(update_fields=["name", "gold_vat_rate", "updated_at"])
            audit(request.user, year, "ویرایش تنظیمات سال مالی", year.name)
        return redirect("fiscal_years")
    return render(request, "simple_form.html", {"title": "ویرایش سال مالی", "form": form, "back": reverse("fiscal_years")})

