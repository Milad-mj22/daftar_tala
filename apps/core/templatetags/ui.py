from decimal import Decimal
from django import template
from django.utils import timezone
from django.utils.html import format_html
import jdatetime
from apps.gold.calculations import rounded
from apps.core.money import Money, grouped_money

register = template.Library()
PERSIAN = str.maketrans("0123456789,.", "۰۱۲۳۴۵۶۷۸۹٬٫")


@register.filter
def fa(value):
    return str(value).translate(PERSIAN) if value is not None else ""


@register.filter
def number(value, places=None):
    if value is None or value == "":
        return "—"
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    if places is not None:
        value = rounded(value, int(places))
    body = format(value, ",f")
    if "." in body:
        body = body.rstrip("0").rstrip(".")
    return fa(body)


@register.simple_tag
def weight(value, shop):
    if value is None:
        return "—"
    return number(rounded(value, shop.weight_places, shop.rounding))


@register.filter
def jalali(value):
    if not value:
        return "—"
    if hasattr(value, "hour"):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        value = value.date()
    return fa(jdatetime.date.fromgregorian(date=value).strftime("%Y/%m/%d"))


@register.filter
def lookup(mapping, key):
    return mapping.get(key, 0)


@register.filter
def signed(value):
    if value is None:
        return "neutral"
    if value > 0:
        return "positive"
    if value < 0:
        return "negative"
    return "neutral"


@register.simple_tag
def money(value, currency="", show_currency=True):
    amount = value if isinstance(value, Money) else Money(value, currency)
    if amount.value is None or amount.value == "":
        return "—"
    return format_html(
        '<span class="money"><bdi dir="ltr">{}</bdi>{}<small class="money-words">{}</small></span>',
        grouped_money(amount.value), f" {amount.currency}" if amount.currency and show_currency else "", amount.words,
    )


@register.filter
def money_digits(value):
    return grouped_money(value) if value is not None else "—"


ICONS = {
    "logo": '<path d="M3 9 7 4h10l4 5-9 12L3 9Z"/><path d="M3 9h18M7 4l5 17 5-17"/>',
    "dashboard": '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
    "invoice": '<path d="M6 3h12a1 1 0 0 1 1 1v17l-3.5-2-3.5 2-3.5-2L5 21V4a1 1 0 0 1 1-1ZM8 8h8M8 12h8M8 16h4"/>',
    "people": '<circle cx="9" cy="8" r="3"/><path d="M3 20v-2a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v2m2-15a3 3 0 0 1 0 6m4 9v-2a5 5 0 0 0-3-4.6"/>',
    "wallet": '<path d="M20 8V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-2M3 8h17"/><path d="M22 9h-5a3 3 0 0 0 0 6h5V9Zm-5 3h.01"/>',
    "stock": '<path d="m3 7 9-4 9 4v10l-9 4-9-4V7Zm0 0 9 4m9-4-9 4m0 0v10m-4.5-16L16 9"/>',
    "swap": '<path d="M4 8h16l-4-4M20 16H4l4 4"/>',
    "report": '<path d="M4 3v17h17M8 16v-4m5 4V8m5 8V5"/>',
    "settings": '<path d="m10 3-.8 2.4-2 .9-2.4-.7L3 8.7l1.8 1.8v3L3 15.3l1.8 3.1 2.4-.7 2 .9.8 2.4h4l.8-2.4 2-.9 2.4.7 1.8-3.1-1.8-1.8v-3L21 8.7l-1.8-3.1-2.4.7-2-.9L14 3Z"/><circle cx="12" cy="12" r="3"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    "chevron": '<path d="m9 6 6 6-6 6"/>',
    "left": '<path d="m14 6-6 6 6 6"/>',
    "up": '<path d="m7 13 5-5 5 5M12 8v9"/>',
    "down": '<path d="m7 11 5 5 5-5m-5 5V7"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "pause": '<path d="M9 5v14m6-14v14"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "logout": '<path d="M10 17l-5-5 5-5m-5 5h12m-5-8h6a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-6"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6"/><path d="m15 15 5 5"/>',
    "download": '<path d="M12 3v12m-4-4 4 4 4-4M5 16v4h14v-4"/>',
    "share": '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 10.5 6.8-4m-6.8 7 6.8 4"/>',
    "print": '<path d="M6 9V3h12v6M6 17H3v-6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v6h-3M6 14h12v7H6z"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
}


@register.simple_tag
def icon(name, size=20):
    return format_html(
        '<svg width="{}" height="{}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>',
        size, size, template.defaultfilters.safe(ICONS.get(name, "")),
    )

