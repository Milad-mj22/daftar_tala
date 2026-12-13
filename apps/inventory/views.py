from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.core.audit import audit
from apps.core.forms import DateRange
from apps.core.fiscal import validate_fiscal_write
from apps.core.models import Shop
from apps.core.money import money_amount
from apps.gold.calculations import exact_arithmetic, grams_from, weight_in
from apps.units.models import Unit
from .forms import MovementCostForm, MovementForm, QuoteForm
from .models import Movement, StockQuote
from .services import stock_prices, stock_totals


@permission_required("inventory.view_movement", raise_exception=True)
@exact_arithmetic
def inventory(request):
    year = request.fiscal_year
    movements = year.scope(Movement.objects.select_related("invoice", "settlement", "conversion", "created_by"))
    shop = Shop.current()
    quotes = stock_prices(shop.currency)
    factor = Unit.objects.get(code="mithqal").grams
    totals = stock_totals(movements.filter(date__lte=year.work_date(timezone.localdate())))
    rows = [(purity, grams, weight_in(grams, factor), quotes.get(purity),
             money_amount(grams * quotes[purity], shop) if purity in quotes else None)
            for purity, grams in sorted(totals.items())]
    filters = DateRange(request.GET)
    if filters.is_valid():
        if filters.cleaned_data["start"]:
            movements = movements.filter(date__gte=filters.cleaned_data["start"])
        if filters.cleaned_data["end"]:
            movements = movements.filter(date__lte=filters.cleaned_data["end"])
    return render(request, "inventory.html", {"title": "موجودی طلا", "rows": rows, "movements": movements, "filters": filters})


@permission_required("inventory.add_movement", raise_exception=True)
def new_movement(request):
    shop = Shop.current()
    form = MovementForm(request.POST or None, fiscal_year=request.fiscal_year)
    form.fields["cost_amount"].label += f" ({shop.currency})"
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        kind = data["kind"]
        grams = grams_from(data["weight"], data["unit"].grams)
        if kind == Movement.Kind.OUT or (kind == Movement.Kind.ADJUSTMENT and data["decrease"]):
            grams = -grams
        if not grams:
            form.add_error("weight", "وزن کمتر از دقت ثبت است.")
        else:
            try:
                with transaction.atomic():
                    validate_fiscal_write(request.fiscal_year, data["date"])
                    record, created = Movement.objects.get_or_create(token=data["token"], defaults={
                        "date": data["date"], "kind": kind, "purity": data["purity"].value, "grams": grams,
                        "cost_amount": data["cost_amount"],
                        "cost_currency": shop.currency if data["cost_amount"] is not None else "",
                        "notes": data["notes"], "created_by": request.user,
                    })
                    if created:
                        audit(request.user, record, "ثبت سند موجودی", record.notes)
            except ValidationError as error:
                form.add_error("date", error)
            else:
                messages.success(request, "سند موجودی ذخیره شد.")
                return redirect("inventory")
    return render(request, "simple_form.html", {"title": "سند موجودی جدید", "form": form, "weight_preview": True})


@permission_required("inventory.change_movement", raise_exception=True)
@require_http_methods(["GET", "POST"])
def movement_cost(request, pk):
    queryset = request.fiscal_year.scope(Movement.objects.filter(
        kind__in=(Movement.Kind.INITIAL, Movement.Kind.IN, Movement.Kind.ADJUSTMENT),
    ))
    movement = get_object_or_404(queryset, pk=pk)
    if not movement.can_set_cost:
        return redirect("inventory")
    currency = movement.cost_currency or Shop.current().currency
    form = MovementCostForm(request.POST if request.method == "POST" else None,
                            initial={"cost_amount": movement.cost_amount})
    form.fields["cost_amount"].label += f" ({currency})"
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                validate_fiscal_write(request.fiscal_year, movement.date)
                movement = get_object_or_404(queryset.select_for_update(), pk=pk)
                previous = movement.cost_amount
                movement.cost_amount = form.cleaned_data["cost_amount"]
                movement.cost_currency = currency if movement.cost_amount is not None else ""
                movement.save(update_fields=["cost_amount", "cost_currency", "updated_at"])
                audit(request.user, movement, "ثبت بهای ورود موجودی",
                      f"{previous if previous is not None else 'نامشخص'} ← "
                      f"{movement.cost_amount if movement.cost_amount is not None else 'نامشخص'} ({currency})")
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "بهای ورود ذخیره شد و سود فروش‌های مرتبط دوباره محاسبه می‌شود.")
            return redirect("inventory")
    return render(request, "simple_form.html", {
        "title": "بهای تمام‌شده ورود طلا", "form": form, "back": reverse("inventory"),
        "note": f"سند موجودی شماره {movement.pk} · عیار {movement.purity}. تغییر مبلغ روی سود فروش‌های مرتبط اثر می‌گذارد.",
    })


@permission_required("inventory.change_stockquote", raise_exception=True)
def quote(request):
    form = QuoteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            record, _ = StockQuote.objects.update_or_create(purity=data["purity"].value,
                defaults={"gram_price": data["gram_price"], "currency": Shop.current().currency,
                          "created_by": request.user})
            audit(request.user, record, "ارزش‌گذاری موجودی", str(record.gram_price))
        messages.success(request, "ارزش هر گرم ذخیره شد.")
        return redirect("inventory")
    return render(request, "simple_form.html", {"title": "ارزش‌گذاری موجودی", "form": form})

