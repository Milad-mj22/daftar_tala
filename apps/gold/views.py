from datetime import timedelta

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.core.models import Shop
from apps.core.money import Money, convert_iranian_currency, grouped_money, market_currency
from apps.core.templatetags.ui import fa, jalali

from .market import market_snapshot

MESSAGES = {
    "authorization": "کلید طلاسنج پذیرفته نشد.",
    "attribution": "طلاسنج تأیید محل نمایش را لازم دانسته است.",
    "quota": "سهمیه درخواست طلاسنج موقتاً پر شده است.",
    "stale": "آخرین نرخ ذخیره‌شده",
    "unavailable": "دریافت نرخ تازه ممکن نشد.",
}


@require_GET
@never_cache
def market_prices(request):
    snapshot = market_snapshot()
    if snapshot is None:
        return JsonResponse({"status": "ویجت رایگان طلاسنج فعال است."})
    updated = snapshot.source_updated_at
    age = timezone.now() - updated if updated else None
    status = MESSAGES.get(snapshot.last_error, "")
    if not status and (age is None or age > timedelta(minutes=5)):
        status = "آخرین نرخ ذخیره‌شده" if updated else "در انتظار دریافت نرخ"
    local = timezone.localtime(updated) if updated else None
    currency = market_currency(Shop.current().currency)
    gram = convert_iranian_currency(snapshot.gram_price, "تومان", currency) if snapshot.gram_price is not None else None
    mithqal = convert_iranian_currency(snapshot.mithqal_price, "تومان", currency) if snapshot.mithqal_price is not None else None
    return JsonResponse({
        "gram_price": grouped_money(gram) if gram is not None else "—",
        "mithqal_price": grouped_money(mithqal) if mithqal is not None else "—",
        "gram_words": Money(gram, currency).words,
        "mithqal_words": Money(mithqal, currency).words,
        "currency": currency,
        "source_updated_at": updated.isoformat() if updated else None,
        "source_time": f"{jalali(local)} · {fa(local.strftime('%H:%M'))}" if local else "",
        "status": status,
    })

