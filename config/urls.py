from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from apps.accounting import views as accounting
from apps.contacts import views as contacts
from apps.conversions import views as conversions
from apps.core import views as core
from apps.core import fiscal_views
from apps.core import pwa
from apps.core import share_views
from apps.gold.views import market_prices
from apps.inventory import views as inventory
from apps.invoices import views as invoices
from apps.reports.views import reports, share_report
from apps.settlements import views as settlements


def secure(route, view, name):
    return path(route, login_required(view), name=name)


urlpatterns = [
    path("favicon.ico", pwa.favicon, name="favicon"),
    path("manifest.webmanifest", pwa.manifest, name="pwa_manifest"),
    path("service-worker.js", pwa.service_worker, name="pwa_service_worker"),
    path("admin/", admin.site.urls),
    path("login/", LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    secure("", core.dashboard, "dashboard"),
    secure("fiscal-years/", fiscal_views.fiscal_years, "fiscal_years"),
    secure("fiscal-years/new/", fiscal_views.new_fiscal_year, "new_fiscal_year"),
    secure("fiscal-years/<int:pk>/select/", fiscal_views.select_fiscal_year, "select_fiscal_year"),
    secure("fiscal-years/<int:pk>/edit/", fiscal_views.edit_fiscal_year, "edit_fiscal_year"),
    secure("contacts/", contacts.contacts, "contacts"),
    secure("contacts/new/", contacts.edit_contact, "new_contact"),
    secure("contacts/<int:pk>/", contacts.contact, "contact"),
    secure("contacts/<int:pk>/edit/", contacts.edit_contact, "edit_contact"),
    secure("contacts/<int:pk>/adjustment/", accounting.adjustment, "adjustment"),
    secure("ledger/<int:pk>/", accounting.entry, "entry"),
    secure("invoices/", invoices.invoices, "invoices"),
    secure("invoices/new/", invoices.new_invoice, "new_invoice"),
    secure("invoices/new/calendar/", invoices.invoice_calendar, "invoice_calendar"),
    secure("invoices/new/rate/<int:purity_id>/", invoices.invoice_gram_rate, "invoice_gram_rate"),
    secure("invoices/new/line-preview/", invoices.invoice_line_preview, "invoice_line_preview"),
    secure("invoices/<int:pk>/", invoices.invoice, "invoice"),
    secure("invoices/<int:pk>/void/", invoices.cancel_invoice, "cancel_invoice"),
    secure("invoices/<int:pk>/print/", invoices.printable, "print_invoice"),
    secure("invoices/<int:pk>/share/", invoices.share_invoice, "share_invoice"),
    secure("invoices/<int:pk>/settle/", settlements.new_settlement, "settle_invoice"),
    secure("settlements/", settlements.settlements, "settlements"),
    secure("settlements/new/", settlements.new_settlement, "new_settlement"),
    secure("settlements/<int:pk>/", settlements.settlement, "settlement"),
    secure("settlements/<int:pk>/void/", settlements.cancel_settlement, "cancel_settlement"),
    secure("inventory/", inventory.inventory, "inventory"),
    secure("inventory/new/", inventory.new_movement, "new_movement"),
    secure("inventory/<int:pk>/cost/", inventory.movement_cost, "movement_cost"),
    secure("inventory/quote/", inventory.quote, "quote"),
    secure("conversions/", conversions.conversions, "conversions"),
    secure("conversions/new/", conversions.new_conversion, "new_conversion"),
    secure("reports/", reports, "reports"),
    secure("reports/share/", share_report, "share_report"),
    secure("shares/", share_views.shared_documents, "shared_documents"),
    secure("shares/<int:pk>/revoke/", share_views.revoke_share, "revoke_share"),
    path("s/<slug:token>/", share_views.public_share, name="public_share"),
    secure("weight-preview/", core.weight_preview, "weight_preview"),
    secure("market-prices/", market_prices, "market_prices"),
    secure("settings/", core.preferences, "preferences"),
    secure("settings/<slug:section>/", core.preference_section, "preference_section"),
    secure("settings/<slug:section>/<int:pk>/", core.preference_section, "edit_preference"),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

