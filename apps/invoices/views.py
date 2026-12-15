from datetime import timedelta
from decimal import Decimal
import uuid
import jdatetime

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.forms import DateRange, JALALI_MAX_YEAR, JALALI_MIN_YEAR, ReasonForm
from apps.core.models import Shop
from apps.core.money import Money, convert_iranian_currency, decimal_text, grouped_money
from apps.core.share_views import share_document
from apps.core.templatetags.ui import fa, weight
from apps.gold.calculations import (
    INVOICE_REFERENCE_PURITY, ZERO, convert_weight, exact_arithmetic, gold_percentage, grams_from, rounded, weight_in,
)
from apps.gold.market import market_snapshot
from apps.gold.models import Purity
from apps.inventory.costing import inventory_costs, sale_profit
from apps.units.models import Unit
from .forms import Charges, InvoiceForm, LinePreviewForm, Lines, add_invoice_form_row
from .models import ChargeType, Invoice, InvoiceType
from .services import (
    InvoiceDraftAlreadyUsed, LineInput, calculate_gold_vat, invoice_summary, issue_invoice, price_invoice_line, void_invoice,
)


@exact_arithmetic
def market_gram_rate(purity, shop, snapshot):
    if not snapshot or not snapshot.gram_price or not snapshot.source_updated_at:
        return None, "نرخ طلاسنج در دسترس نیست. نرخ هر گرم را وارد کنید."
    base = convert_iranian_currency(Decimal(snapshot.gram_price), "تومان", shop.currency)
    if base is None:
        return None, "برای این واحد پول نرخ خودکار در دسترس نیست."
    price = rounded(base * purity.value / 750, shop.money_places, shop.rounding)
    stale = snapshot.last_error or timezone.now() - snapshot.source_updated_at > timedelta(minutes=5)
    return price, "محاسبه‌شده از آخرین نرخ ذخیره‌شده طلاسنج" if stale else "محاسبه‌شده از نرخ طلاسنج"


@permission_required("invoices.add_invoice", raise_exception=True)
@require_GET
@never_cache
def invoice_gram_rate(request, purity_id):
    purity = get_object_or_404(Purity, pk=purity_id, active=True)
    rate, status = market_gram_rate(purity, Shop.current(), market_snapshot())
    quote = {"status": status}
    if rate is not None:
        quote["rate"] = decimal_text(rate)
    return JsonResponse(quote)


@require_GET
def invoice_calendar(request):
    today = jdatetime.date.fromgregorian(date=timezone.localdate())
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
        if not JALALI_MIN_YEAR <= year <= JALALI_MAX_YEAR:
            raise ValueError
        first = jdatetime.date(year, month, 1)
    except (ValueError, OverflowError):
        return JsonResponse({"error": "ماه یا سال شمسی معتبر نیست."}, status=400)
    last_day = 31 if month <= 6 else 30 if month < 12 or first.isleap() else 29
    return JsonResponse({
        "year": year, "month": month, "offset": first.weekday(), "days": last_day,
        "today": [today.year, today.month, today.day],
        "min_year": JALALI_MIN_YEAR, "max_year": JALALI_MAX_YEAR,
    })


@permission_required("invoices.add_invoice", raise_exception=True)
@require_POST
@never_cache
@exact_arithmetic
def invoice_line_preview(request):
    form = LinePreviewForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "وزن، عیار یا نرخ ردیف را بررسی کنید."}, status=400)
    data = form.cleaned_data
    shop = Shop.current()
    grams = grams_from(data["weight"], data["unit"].grams)
    mithqal = Unit.objects.get(code="mithqal").grams
    response = {"grams": weight(grams, shop), "mithqals": weight(weight_in(grams, mithqal), shop)}
    purity = data["purity"]
    if not purity:
        return JsonResponse(response)
    equivalent = convert_weight(grams, purity.value, INVOICE_REFERENCE_PURITY)
    response.update({"equivalent": weight(equivalent, shop), "reference_purity": fa(INVOICE_REFERENCE_PURITY)})
    formset = Charges(request.POST, prefix="charges")
    if not formset.is_valid():
        return JsonResponse({**response, "error": "نوع و مقدار اجرت یا درصد را بررسی کنید."})
    charges = [item for item in formset.cleaned_data if item and not item.get("DELETE")]
    gold = [item for item in charges if item["type"].basis == ChargeType.Basis.GOLD]
    if gold:
        fee = sum((gold_percentage(equivalent, -item["rate"] if item["type"].subtract else item["rate"])
                   for item in gold), ZERO)
        response.update({"gold_fees": weight(fee, shop), "gold_total": weight(equivalent + fee, shop)})
    if data["gram_price"] is not None:
        charges.sort(key=lambda item: item["type"].order)
        _, amounts, total = price_invoice_line(grams, purity.value, data["gram_price"], charges,
                                               shop.money_places, shop.rounding)
        if request.POST.get("gold_vat") == "1":
            rate = request.fiscal_year.gold_vat_rate
            if rate is None:
                response["error"] = "در تنظیمات سال مالی برای ارزش افزوده نرخ تعیین کنید."
            elif any(item["type"].category == ChargeType.Category.TAX for item in charges):
                response["error"] = "برای محاسبه خودکار، مالیات دستی را از این ردیف حذف کنید."
            else:
                taxable, vat = calculate_gold_vat(charges, amounts, rate, shop.money_places, shop.rounding)
                total += vat
                response["tax"] = grouped_money(vat)
                response["taxable"] = grouped_money(taxable)
        response.update({"total": grouped_money(total), "total_words": Money(total, shop.currency).words,
                         "currency": shop.currency})
    return JsonResponse(response)


@permission_required("invoices.view_invoice", raise_exception=True)
def invoices(request):
    documents = request.fiscal_year.scope(Invoice.objects.select_related("contact").prefetch_related("settlements"))
    filters = DateRange(request.GET)
    kind = request.GET.get("kind")
    if kind in InvoiceType.values:
        documents = documents.filter(kind=kind)
    if filters.is_valid():
        if filters.cleaned_data["start"]:
            documents = documents.filter(date__gte=filters.cleaned_data["start"])
        if filters.cleaned_data["end"]:
            documents = documents.filter(date__lte=filters.cleaned_data["end"])
    return render(request, "invoices.html", {
        "title": "فاکتورها", "documents": documents, "filters": filters, "types": InvoiceType.choices,
    })


@permission_required("invoices.add_invoice", raise_exception=True)
@require_http_methods(["GET", "POST"])
@never_cache
def new_invoice(request):
    data = request.POST if request.method == "POST" else None
    row_action = data.get("add_row", "") if data is not None else ""
    row_error = ""
    if row_action:
        data, row_error = add_invoice_form_row(data, row_action)
    default_purity = Purity.objects.filter(active=True, value=INVOICE_REFERENCE_PURITY).first() if data is None else None
    form = InvoiceForm(data, fiscal_year=request.fiscal_year, initial={
        "kind": request.GET.get("kind", "sale"), "contact": request.GET.get("contact"), "gold_purity": default_purity,
    })
    lines = Lines(data, prefix="lines")
    sets = [(line, Charges(data, prefix=f"charges-{index}")) for index, line in enumerate(lines)]
    if request.method == "POST" and not row_action:
        valid = form.is_valid() & lines.is_valid()
        items = []
        missing_rates = []
        for line, charges in sets:
            if not line.cleaned_data or line.cleaned_data.get("DELETE"):
                continue
            if charges.is_valid():
                auto_price = "gram_price" in line.cleaned_data and line.cleaned_data["gram_price"] is None
                items.append(LineInput(line.cleaned_data, [item for item in charges.cleaned_data
                                                            if item and not item.get("DELETE")], auto_price))
                if auto_price:
                    missing_rates.append(line)
            else:
                valid = False
        if valid and missing_rates:
            shop, snapshot = Shop.current(), market_snapshot()
            for line in missing_rates:
                price, status = market_gram_rate(line.cleaned_data["purity"], shop, snapshot)
                if price is None:
                    line.add_error("gram_price", status)
                    valid = False
                else:
                    line.cleaned_data["gram_price"] = price
        if valid:
            try:
                document = issue_invoice(form.cleaned_data, items, request.user, request.fiscal_year)
            except InvoiceDraftAlreadyUsed as error:
                replaced = data.copy()
                replaced["token"] = str(uuid.uuid4())
                form = InvoiceForm(replaced, fiscal_year=request.fiscal_year)
                form.is_valid()
                form.add_error(None, error)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, "فاکتور و سند حساب ثبت شدند.")
                return redirect("invoice", pk=document.pk)
        else:
            row_error = "فاکتور ثبت نشد. موارد مشخص‌شده در فرم را بررسی کنید."
    return render(request, "invoice_form.html", {
        "title": "صدور فاکتور", "form": form, "lines": lines, "line_sets": sets, "empty_line": lines.empty_form,
        "reference_purity": INVOICE_REFERENCE_PURITY, "empty_charges": Charges(prefix="charges-ROWINDEX"), "adding_row": bool(row_action), "row_error": row_error,
    })


@permission_required("invoices.view_invoice", raise_exception=True)
def invoice(request, pk):
    document = get_object_or_404(request.fiscal_year.scope(Invoice.objects.select_related("contact", "created_by")), pk=pk)
    context = {"title": f"فاکتور {document.number}", "document": document,
               "reason": ReasonForm(), **invoice_summary(document)}
    if document.kind == InvoiceType.SALE and not document.voided_at and request.user.has_perm("inventory.view_movement"):
        _, costs = inventory_costs(request.fiscal_year, through=document.date)
        context["gross"], context["gross_lines"] = sale_profit(document, context["lines"], costs)
    return render(request, "invoice.html", context)


@permission_required("invoices.void_invoice", raise_exception=True)
@require_POST
def cancel_invoice(request, pk):
    document = get_object_or_404(request.fiscal_year.scope(Invoice.objects.all()), pk=pk)
    form = ReasonForm(request.POST)
    if form.is_valid():
        void_invoice(document, request.user, form.cleaned_data["reason"], request.fiscal_year.work_date(timezone.localdate()))
        messages.success(request, "فاکتور و تسویه‌های آن با سند معکوس ابطال شدند.")
    else:
        messages.error(request, "دلیل ابطال الزامی است.")
    return redirect("invoice", pk=pk)


def invoice_print_context(request, pk):
    document = get_object_or_404(request.fiscal_year.scope(Invoice.objects.select_related("contact")), pk=pk)
    shop = Shop.current()
    paper = request.GET.get("paper", shop.paper)
    issuer = document.shop_snapshot
    print_logo = issuer.get("logo") if issuer else shop.logo.name
    return {
        "title": document.number, "document": document, "paper": paper if paper in {"A4", "A5"} else shop.paper,
        "print_issuer": issuer or shop, "print_contact": document.contact_snapshot or document.contact,
        "print_logo_name": print_logo or "", "print_logo_url": default_storage.url(print_logo) if print_logo else "",
        **invoice_summary(document),
    }


@permission_required("invoices.view_invoice", raise_exception=True)
def printable(request, pk):
    from apps.core.exports import pdf_response
    context = invoice_print_context(request, pk)
    if request.GET.get("format") == "pdf":
        return pdf_response(request, "invoice_print.html", context, f"invoice-{pk}")
    return render(request, "invoice_print.html", context)


@permission_required("invoices.view_invoice", raise_exception=True)
@require_POST
def share_invoice(request, pk):
    context = invoice_print_context(request, pk)
    document = context["document"]
    title = f"فاکتور {document.get_kind_display()} {document.number}"
    return share_document(request, "invoice_print.html", context, title)

