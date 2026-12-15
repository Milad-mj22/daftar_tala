from collections import defaultdict
from django import forms
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_safe
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone

from apps.accounting.models import Entry
from apps.accounting.services import cash_in_base
from apps.contacts.models import Contact
from apps.conversions.models import Conversion
from apps.core.forms import DateRange
from apps.core.exports import excel_response, pdf_response
from apps.core.models import Shop
from apps.core.share_views import share_document, wants_json
from apps.core.templatetags.ui import fa
from apps.core.money import Money, money_amount
from apps.gold.calculations import INVOICE_REFERENCE_PURITY, ZERO, convert_weight, exact_arithmetic, weight_in
from apps.inventory.costing import inventory_costs, sale_profit
from apps.inventory.models import Movement
from apps.inventory.services import stock_prices, stock_totals
from apps.invoices.models import Invoice, InvoiceType
from apps.invoices.services import invoice_summary
from apps.settlements.models import Instrument, Settlement
from apps.units.models import Unit


REPORTS = {
    "trade": ("خرید و فروش", "invoices.view_invoice", "invoice"),
    "unpaid": ("فاکتورهای تسویه‌نشده", "invoices.view_invoice", "clock"),
    "debt": ("بدهکاران", "accounting.view_entry", "people"),
    "credit": ("بستانکاران", "accounting.view_entry", "people"),
    "ledger": ("گردش حساب اشخاص", "accounting.view_entry", "report"),
    "stock": ("موجودی به تفکیک عیار", "inventory.view_movement", "stock"),
    "conversion": ("تبدیل عیار", "conversions.view_conversion", "swap"),
    "usd": ("تسویه‌های دلاری", "settlements.view_settlement", "wallet"),
    "gold": ("تسویه‌های طلایی", "settlements.view_settlement", "logo"),
    "margin": ("سود و اجرت فاکتورها", "invoices.view_invoice", "report"),
    "gross_profit": ("بهای تمام‌شده و سود فروش", "invoices.view_invoice", "report"),
    "vat": ("ارزش افزوده مصنوعات طلا", "invoices.view_invoice", "report"),
}


class ReportFilter(DateRange):
    contact = forms.ModelChoiceField(label="طرف حساب", queryset=Contact.objects.all().order_by("name"), required=False)
    invoice_kind = forms.ChoiceField(label="نوع فاکتور", required=False, choices=[("", "همه"), *InvoiceType.choices])


def ranged(query, filters):
    if filters.get("start"):
        query = query.filter(date__gte=filters["start"])
    if filters.get("end"):
        query = query.filter(date__lte=filters["end"])
    return query


def label(instrument, purity, currency):
    if instrument == Instrument.GOLD:
        return f"گرم، عیار {purity}"
    return "دلار" if instrument == Instrument.USD else currency


def report_amount(value, instrument, currency):
    if instrument == Instrument.GOLD:
        return value
    return Money(value, "دلار" if instrument == Instrument.USD else currency)


@exact_arithmetic
def report_table(kind, filters, shop, year):
    person = filters.get("contact")
    if kind == "gross_profit":
        invoices = ranged(year.scope(Invoice.objects.filter(kind=InvoiceType.SALE)
                                     .select_related("contact").prefetch_related("lines__charges")), filters)
        if person:
            invoices = invoices.filter(contact=person)
        end = filters.get("end")
        _, costs = inventory_costs(year, through=end)
        rows = []
        for invoice in invoices:
            if invoice.voided_at and (end is None or (invoice.voided_on or timezone.localdate(invoice.voided_at)) <= end):
                continue
            totals, _ = sale_profit(invoice, invoice.lines.all(), costs)
            if totals.cost is None and totals.revenue is None:
                status = "بهای تمام‌شده و مبلغ فروش نامشخص"
            elif totals.cost is None:
                status = "بهای تمام‌شده نامشخص"
            elif totals.revenue is None:
                status = "مبلغ فروش نامشخص"
            else:
                status = "محاسبه‌شده"
            rows.append([invoice.date, invoice.number, invoice.contact.name, *(
                Money(amount, invoice.currency) for amount in (totals.revenue, totals.cost, totals.profit)
            ), invoice.currency, status])
        return ["تاریخ", "شماره", "طرف حساب", "فروش بدون مالیات", "بهای تمام‌شده",
                "سود ناخالص", "واحد پول", "وضعیت محاسبه"], rows

    if kind == "vat":
        invoices = year.scope(Invoice.objects.filter(gold_vat_rate__isnull=False).select_related("contact")
                              .prefetch_related("lines__charges", "settlements"))
        if person:
            invoices = invoices.filter(contact=person)
        rows = []
        for invoice in invoices:
            summary = invoice_summary(invoice)
            events = [(invoice.date, 1, "صدور")]
            if invoice.voided_at:
                events.append((invoice.voided_on or timezone.localdate(invoice.voided_at), -1, "ابطال"))
            for date, sign, event in events:
                if (filters.get("start") and date < filters["start"]) or (filters.get("end") and date > filters["end"]):
                    continue
                rows.append([date, invoice.number, invoice.contact.name, event,
                             Money(sign * summary["base"], invoice.currency),
                             Money(sign * summary["taxable_total"], invoice.currency), invoice.gold_vat_rate,
                             Money(sign * summary["gold_vat_total"], invoice.currency)])
        rows.sort(key=lambda row: row[0], reverse=True)
        return ["تاریخ", "شماره", "طرف حساب", "رویداد", "ارزش اصل طلا", "مأخذ ارزش افزوده",
                "نرخ (%)", "مالیات و عوارض"], rows

    if kind in {"trade", "unpaid", "margin"}:
        invoices = ranged(year.scope(Invoice.objects.select_related("contact").prefetch_related("lines__charges", "settlements")), filters)
        as_of = (filters.get("end") or year.work_date(timezone.localdate())) if kind == "unpaid" else None
        if as_of:
            invoices = invoices.filter(date__lte=as_of)
        if person:
            invoices = invoices.filter(contact=person)
        if filters.get("invoice_kind"):
            invoices = invoices.filter(kind=filters["invoice_kind"])
        headers = ["تاریخ", "شماره", "طرف حساب", "نوع فاکتور"]
        rows = []
        for invoice in invoices:
            summary = invoice_summary(invoice, as_of=as_of)
            if kind == "unpaid" and not summary["remaining"]:
                continue
            if kind == "margin" and invoice.voided_at:
                continue
            row = [invoice.date, invoice.number, invoice.contact.name, invoice.get_kind_display()]
            if kind == "margin":
                row.extend(Money(summary["charges"].get(key, ZERO), invoice.currency)
                           for key in ("labor", "profit", "discount", "tax"))
                row.append(convert_weight(summary["gold_fees"], invoice.reference_purity, INVOICE_REFERENCE_PURITY))
            elif kind == "unpaid":
                instrument = Instrument.GOLD if invoice.gold_purity else Instrument.CASH
                row.extend(report_amount(value, instrument, invoice.currency)
                           for value in (invoice.due, summary["paid"], summary["remaining"]))
                row.append(label(instrument, invoice.gold_purity, invoice.currency))
            else:
                row.extend([summary["total_weight"], Money(invoice.total, invoice.currency), invoice.currency,
                            "ابطال شده" if invoice.voided_at else "ثبت شده"])
            rows.append(row)
        extras = {"trade": ["گرم", "جمع فاکتور", "واحد", "وضعیت"],
                  "unpaid": ["تعهد", "تسویه", "مانده", "واحد"],
                  "margin": ["اجرت", "سود", "تخفیف", "مالیات", f"اجرت طلایی (گرم عیار {fa(INVOICE_REFERENCE_PURITY)})"]}
        return headers + extras[kind], rows

    if kind in {"debt", "credit", "ledger"}:
        entries = year.scope(Entry.objects.select_related("contact", "invoice", "settlement"))
        if person:
            entries = entries.filter(contact=person)
        if kind == "ledger":
            return ["تاریخ", "طرف حساب", "نوع سند", "حساب", "مقدار", "فاکتور", "شرح"], [
                [entry.date, entry.contact.name, entry.get_kind_display(), label(entry.instrument, entry.purity, entry.currency),
                 report_amount(entry.amount, entry.instrument, entry.currency),
                 entry.invoice.number if entry.invoice else "", entry.notes] for entry in ranged(entries, filters)
            ]
        entries = entries.filter(date__lte=filters.get("end") or year.work_date(timezone.localdate()))
        totals = defaultdict(lambda: ZERO)
        opening = defaultdict(lambda: ZERO)
        names = {}
        for entry in entries:
            names[entry.contact_id] = entry.contact.name
            currency, amount = cash_in_base(entry, shop.currency)
            key = (entry.contact_id, entry.instrument, entry.purity, currency)
            totals[key] += amount
            if filters.get("start") and entry.date < filters["start"]:
                opening[key] += amount
        return ["طرف حساب", "حساب", "مانده ابتدای دوره", "گردش خالص دوره", "مانده پایان دوره"], [
            [names[pk], label(instrument, purity, currency), *(
                report_amount(value, instrument, currency) for value in (
                    opening[pk, instrument, purity, currency], amount - opening[pk, instrument, purity, currency], amount)
            )]
            for (pk, instrument, purity, currency), amount in totals.items() if (amount > 0 if kind == "debt" else amount < 0)
        ]

    if kind == "stock":
        movements = year.scope(Movement.objects.filter(date__lte=filters.get("end") or year.work_date(timezone.localdate())))
        totals = stock_totals(movements)
        opening = stock_totals(movements.filter(date__lt=filters["start"])) if filters.get("start") else {}
        factor = Unit.objects.get(code="mithqal").grams
        quotes = stock_prices(shop.currency)
        return ["عیار", "ابتدای دوره (گرم)", "گردش دوره (گرم)", "مانده (گرم)", "مانده (مثقال)",
                "نرخ فعلی هر گرم", "ارزش به نرخ فعلی"], [
            [purity, opening.get(purity, ZERO), amount - opening.get(purity, ZERO),
             amount, weight_in(amount, factor), Money(quotes.get(purity), shop.currency),
             Money(money_amount(amount * quotes[purity], shop) if purity in quotes else None, shop.currency)]
            for purity, amount in sorted(totals.items())
        ]

    if kind == "conversion":
        records = ranged(year.scope(Conversion.objects.select_related("contact", "invoice")), filters)
        if person:
            records = records.filter(contact=person)
        return ["تاریخ", "طرف حساب", "عیار مبدأ", "عیار مقصد", "گرم مبدأ", "گرم مقصد", "اختلاف وزن", "فاکتور", "وضعیت"], [
            [item.date, item.contact.name if item.contact else "", item.source, item.target, item.before, item.after,
             item.difference, item.invoice.number if item.invoice else "", "ابطال شده" if item.voided_at else "ثبت شده"]
            for item in records
        ]

    records = ranged(year.scope(Settlement.objects.select_related("contact", "invoice").filter(instrument=kind)), filters)
    if person:
        records = records.filter(contact=person)
    common = ["تاریخ", "طرف حساب", "جهت", "روش", "فاکتور", "وضعیت"]
    def common_values(item):
        return [item.date, item.contact.name, item.get_direction_display(), item.method,
                item.invoice.number if item.invoice else "", "ابطال شده" if item.voided_at else "ثبت شده"]
    if kind == "usd":
        return common + ["دلار", "نرخ دلار", "معادل پولی", "واحد پول"], [
            common_values(item) + [Money(item.amount, "دلار"), Money(item.usd_rate, item.currency),
                                   Money(item.cash_value, item.currency), item.currency] for item in records
        ]
    return common + ["گرم", "عیار", "نرخ هر گرم", "معادل پولی", "واحد پول", "مقدار اعمال‌شده", "واحد مبلغ اعمال‌شده"], [
        common_values(item) + [item.grams, item.purity, Money(item.gold_rate, item.currency),
            Money(item.cash_value, item.currency), item.currency,
            item.applied if not item.invoice or item.invoice.gold_purity else Money(item.applied, item.invoice.currency),
            label(Instrument.GOLD if not item.invoice or item.invoice.gold_purity else Instrument.CASH,
                  item.invoice.gold_purity if item.invoice and item.invoice.gold_purity else item.purity,
                  item.invoice.currency if item.invoice else shop.currency)]
        for item in records
    ]


def report_context(request, parameters):
    choices = {key: value for key, value in REPORTS.items() if request.user.has_perm(value[1])}
    if not request.user.has_perm("inventory.view_movement"):
        choices.pop("gross_profit", None)
    if not choices:
        raise PermissionDenied
    kind = parameters.get("kind", next(iter(choices)))
    if kind not in choices:
        raise PermissionDenied
    title = choices[kind][0]
    form = ReportFilter(parameters)
    if kind not in {"trade", "unpaid", "margin"}:
        del form.fields["invoice_kind"]
    if kind == "stock":
        del form.fields["contact"]
    shop = Shop.current()
    valid = form.is_valid()
    header, rows = report_table(kind, form.cleaned_data, shop, request.fiscal_year) if valid else ([], [])
    return {"title": title, "kind": kind, "choices": choices, "form": form, "header": header, "rows": rows,
            "paper": shop.paper, "landscape": len(header) >= 7, "allow_public_share": kind != "gross_profit",
            "filter_start": form.cleaned_data.get("start"), "filter_end": form.cleaned_data.get("end")}


@require_safe
def reports(request):
    context = report_context(request, request.GET)
    valid = context["form"].is_valid()
    kind = context["kind"]
    export = request.GET.get("format")
    if valid and export == "xlsx":
        return excel_response(context["header"], context["rows"], f"report-{kind}")
    if valid and export == "pdf":
        return pdf_response(request, "report_print.html", context, f"report-{kind}")
    if valid and export == "print":
        return render(request, "report_print.html", context)
    return render(request, "reports.html", context)


@require_POST
def share_report(request):
    if request.POST.get("kind") == "gross_profit":
        raise PermissionDenied
    context = report_context(request, request.POST)
    form = context["form"]
    expected_year = request.POST.get("fiscal_year")
    if expected_year and expected_year != str(request.fiscal_year.pk):
        form.add_error(None, "سال مالی عوض شده است. گزارش را دوباره از سال موردنظر باز کنید.")
    if not form.is_valid():
        if wants_json(request):
            errors = [" ".join(errors) for errors in form.errors.values()]
            return JsonResponse({"error": " ".join(errors)}, status=400)
        messages.error(request, "لینک ساخته نشد. فیلترهای مشخص‌شده را بررسی کنید.")
        return render(request, "reports.html", context, status=400)
    return share_document(request, "report_print.html", context, f'گزارش {context["title"]}')

