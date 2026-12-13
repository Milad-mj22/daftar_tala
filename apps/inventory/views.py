from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from apps.core.audit import audit
from apps.core.forms import DateRange
from apps.core.fiscal import validate_fiscal_write
from apps.core.models import Shop
from apps.core.money import money_amount
from apps.gold.calculations import exact_arithmetic, grams_from, weight_in
from apps.units.models import Unit
from .forms import MovementForm, QuoteForm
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
    form = MovementForm(request.POST or None, fiscal_year=request.fiscal_year)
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

