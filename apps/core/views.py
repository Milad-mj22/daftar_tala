from collections import defaultdict
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.forms import modelform_factory, Textarea
from django.forms.models import model_to_dict
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.accounting.models import Entry
from apps.contacts.models import Contact
from apps.gold.calculations import (INVOICE_REFERENCE_PURITY, ZERO, convert_weight, exact_arithmetic,
                                    gold_percentage, grams_from, weight_in)
from apps.gold.models import Purity
from apps.inventory.models import Movement
from apps.inventory.services import stock_totals
from apps.invoices.models import ChargeType, Invoice, InvoiceType
from apps.invoices.services import invoice_summary
from apps.settlements.models import Instrument, Method
from apps.units.forms import UnitForm
from apps.units.models import Unit
from .audit import audit
from .forms import NumberField, PositiveNumber, ShopForm
from .models import Audit, Shop
from .money import IRANIAN_CURRENCY_RATES, convert_iranian_currency
from .templatetags.ui import weight


@permission_required("invoices.view_invoice", raise_exception=True)
@exact_arithmetic
def dashboard(request):
    year = request.fiscal_year
    today = year.work_date(timezone.localdate())
    shop = Shop.current()
    currencies = tuple(IRANIAN_CURRENCY_RATES) if shop.currency in IRANIAN_CURRENCY_RATES else (shop.currency,)
    span = 14 if request.GET.get("span") == "14" else 7
    dates = [today - timedelta(days=offset) for offset in range(span - 1, -1, -1)]
    daily = defaultdict(lambda: {"sale": ZERO, "purchase": ZERO})
    active = year.scope(Invoice.objects.filter(voided_at__isnull=True))
    for invoice in active.filter(date__range=[dates[0], today], currency__in=currencies):
        daily[invoice.date][invoice.kind] += convert_iranian_currency(invoice.total, invoice.currency, shop.currency)
    peak = max((value for day in daily.values() for value in day.values()), default=ZERO)
    chart = [(date, [
        (daily[date][kind], 100 * daily[date][kind] / peak if peak else ZERO)
        for kind in (InvoiceType.SALE, InvoiceType.PURCHASE)
    ]) for date in dates]
    documents = list(active.filter(date=today).prefetch_related("lines__charges", "settlements"))
    weights = defaultdict(lambda: ZERO)
    for invoice in documents:
        weights[invoice.kind] += invoice_summary(invoice)["total_weight"]
    accounts = defaultdict(lambda: ZERO)
    can_view_accounts = request.user.has_perm("accounting.view_entry")
    if can_view_accounts:
        for entry in year.scope(Entry.objects.filter(instrument=Instrument.CASH, currency__in=currencies, date__lte=today)):
            accounts[entry.contact_id] += convert_iranian_currency(entry.amount, entry.currency, shop.currency)
    can_view_stock = request.user.has_perm("inventory.view_movement")
    stock = stock_totals(year.scope(Movement.objects.filter(date__lte=today))) if can_view_stock else {}
    return render(request, "dashboard.html", {
        "title": "داشبورد", "today": today, "span": span, "chart": chart, "peak": peak,
        "sale": daily[today]["sale"], "purchase": daily[today]["purchase"],
        "sale_weight": weights["sale"], "purchase_weight": weights["purchase"],
        "stock": sum(stock.values(), ZERO), "stock_count": len([val for val in stock.values() if val]),
        "debt": sum((amount for amount in accounts.values() if amount > 0), ZERO),
        "credit": -sum((amount for amount in accounts.values() if amount < 0), ZERO),
        "count": len(documents), "contacts_count": (Contact.objects.filter(active=True).count()
                                                    if request.user.has_perm("contacts.view_contact") else None),
        "recent": year.scope(Invoice.objects.select_related("contact"))[:6],
        "activity": year.scope(Entry.objects.select_related("contact", "invoice", "settlement"))[:5] if can_view_accounts else [],
        "can_view_accounts": can_view_accounts, "can_view_stock": can_view_stock,
    })


SETTINGS_SECTIONS = {
    "units": ("واحدهای وزن", Unit, UnitForm, ("name", "code", "grams", "active")),
    "purities": ("عیارهای طلا", Purity, None, ("title", "value", "notes", "active")),
    "charges": ("انواع درصد و مبلغ", ChargeType, None, ("name", "basis", "category", "subtract", "order", "active")),
    "methods": ("روش‌های تسویه", Method, None, ("name", "instrument", "active")),
}


@permission_required("core.view_shop", raise_exception=True)
def preferences(request):
    shop = Shop.current()
    form = ShopForm(request.POST or None, request.FILES or None, instance=shop)
    if request.method == "POST":
        if not request.user.has_perm("core.change_shop"):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        before = model_to_dict(shop, fields=form.fields)
        if form.is_valid():
            with transaction.atomic():
                # Keep the sequence owned by invoice issuance.
                changed = form.changed_data
                if changed:
                    form.instance.save(update_fields=changed)
                    changes = "\n".join(f"{form.fields[key].label}: {before[key]} ← {form.cleaned_data[key]}" for key in changed)
                    audit(request.user, shop, "ویرایش تنظیمات فروشگاه", changes)
            messages.success(request, "تنظیمات ذخیره شد.")
            return redirect("preferences")
    return render(request, "preferences.html", {
        "title": "تنظیمات", "form": form, "sections": SETTINGS_SECTIONS,
        "audit_log": Audit.objects.select_related("created_by")[:20] if request.user.has_perm("core.view_audit") else [],
    })


@permission_required("core.view_shop", raise_exception=True)
def preference_section(request, section, pk=None):
    from django.core.exceptions import PermissionDenied
    from django.http import Http404
    if section not in SETTINGS_SECTIONS:
        raise Http404
    title, model, form_class, fields = SETTINGS_SECTIONS[section]
    label = model._meta.label_lower
    app, name = label.split(".")
    if not request.user.has_perm(f"{app}.view_{name}"):
        raise PermissionDenied
    editing = pk is not None or request.GET.get("new") == "1"
    if editing:
        instance = get_object_or_404(model, pk=pk) if pk else None
        permission = f"{app}.{'change' if instance else 'add'}_{name}"
        if not request.user.has_perm(permission):
            raise PermissionDenied
        form_class = form_class or modelform_factory(model, fields=fields,
                                                     widgets={"notes": Textarea(attrs={"rows": 2})})
        form = form_class(request.POST or None, instance=instance)
        before = model_to_dict(instance) if instance else {}
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                record = form.save()
                changes = "\n".join(f"{form.fields[key].label}: {before.get(key, '—')} ← {form.cleaned_data[key]}"
                                    for key in form.changed_data)
                audit(request.user, record, "ویرایش اطلاعات پایه" if instance else "ایجاد اطلاعات پایه", changes)
            messages.success(request, "اطلاعات ذخیره شد.")
            return redirect("preference_section", section=section)
        return render(request, "simple_form.html", {
            "title": title, "form": form, "back": reverse("preference_section", args=[section]),
        })
    return render(request, "preference_section.html", {
        "title": title, "section": section, "records": model.objects.all().order_by("pk"),
        "can_add": request.user.has_perm(f"{app}.add_{name}"),
        "can_edit": request.user.has_perm(f"{app}.change_{name}"),
    })


@require_GET
@exact_arithmetic
def weight_preview(request):
    from django.core.exceptions import PermissionDenied, ValidationError
    if not any(request.user.has_perm(perm) for perm in
               ("invoices.add_invoice", "conversions.add_conversion", "inventory.add_movement")):
        raise PermissionDenied
    try:
        amount = PositiveNumber().clean(request.GET.get("amount"))
        unit = Unit.objects.get(pk=int(request.GET["unit"]), active=True)
        source = request.GET.get("source")
        target = request.GET.get("target")
        grams = grams_from(amount, unit.grams)
        shop = Shop.current()
        factor = Unit.objects.get(code="mithqal").grams
        response = {"grams": weight(grams, shop), "mithqals": weight(weight_in(grams, factor), shop)}
        if source and request.GET.get("invoice") == "1":
            source_value = Purity.objects.get(pk=int(source), active=True).value
            equivalent = convert_weight(grams, source_value, INVOICE_REFERENCE_PURITY)
            rates = request.GET.getlist("gold_rate")
            if len(rates) > 100:
                raise ValidationError("تعداد درصدهای طلایی نامعتبر است.")
            if rates:
                parser = NumberField()
                fees = sum((gold_percentage(equivalent, parser.clean(rate)) for rate in rates), ZERO)
                response.update({"gold_fees": weight(fees, shop), "gold_total": weight(equivalent + fees, shop)})
            response.update({"equivalent": weight(equivalent, shop), "reference_purity": INVOICE_REFERENCE_PURITY})
        elif source and target:
            source_value = Purity.objects.get(pk=int(source), active=True).value
            target_value = Purity.objects.get(pk=int(target), active=True).value
            after = convert_weight(grams, source_value, target_value)
            response.update({"after": weight(after, shop), "difference": weight(after - grams, shop)})
        return JsonResponse(response)
    except (ValidationError, Unit.DoesNotExist, Purity.DoesNotExist, ValueError, KeyError):
        return JsonResponse({"error": "وزن یا واحد معتبر نیست."}, status=400)

