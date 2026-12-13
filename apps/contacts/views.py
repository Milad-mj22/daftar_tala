from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.db import transaction
from django.db.models import Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounting.forms import LedgerFilter
from apps.accounting.services import balances
from apps.core.audit import audit
from apps.core.models import Audit, Shop
from apps.invoices.models import Invoice
from apps.settlements.models import Settlement
from .forms import ContactForm
from .models import Contact, Role


@permission_required("contacts.view_contact", raise_exception=True)
def contacts(request):
    people = Contact.objects.all().order_by("name", "pk")
    query = request.GET.get("q", "").strip()
    if query:
        people = people.filter(Q(name__icontains=query) | Q(phone__icontains=query) | Q(national_id__icontains=query))
    role = request.GET.get("role")
    if role in Role.values:
        people = [person for person in people if role in person.roles]
    return render(request, "contacts.html", {"title": "طرف حساب‌ها", "people": people, "query": query, "roles": Role.choices})


@permission_required("contacts.view_contact", raise_exception=True)
def contact(request, pk):
    person = get_object_or_404(Contact, pk=pk)
    filters = LedgerFilter(request.GET)
    result = {"title": person.name, "person": person, "filters": filters}
    year = request.fiscal_year
    if request.user.has_perm("accounting.view_entry"):
        entries = year.scope(person.entries.select_related("invoice", "settlement", "conversion", "created_by"))
        result["balances"] = balances(entries, Shop.current().currency)
        if filters.is_valid():
            conditions = {"date__gte": "start", "date__lte": "end", "kind": "kind",
                          "invoice__kind": "invoice_kind", "settlement__method": "method"}
            entries = entries.filter(**{field: filters.cleaned_data[key] for field, key in conditions.items()
                                        if filters.cleaned_data[key]})
        result["entries"] = entries
        result["show_entries"] = True
    if request.user.has_perm("invoices.view_invoice"):
        result["invoices"] = year.scope(Invoice.objects.filter(contact=person))
    if request.user.has_perm("settlements.view_settlement"):
        result["settlements"] = year.scope(Settlement.objects.filter(contact=person).select_related("invoice"))
    if request.user.has_perm("core.view_audit"):
        result["audit_log"] = Audit.objects.filter(object_type="contacts.contact", object_id=pk).select_related("created_by")
    return render(request, "contact.html", result)


def edit_contact(request, pk=None):
    from django.core.exceptions import PermissionDenied
    if not request.user.has_perm("contacts.change_contact" if pk else "contacts.add_contact"):
        raise PermissionDenied
    person = get_object_or_404(Contact, pk=pk) if pk else None
    form = ContactForm(request.POST or None, instance=person)
    before = model_to_dict(person) if person else {}
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            record = form.save(commit=False)
            if not person:
                record.created_by = request.user
            record.save()
            detail = "\n".join(f"{form.fields[key].label}: {before.get(key, '—')} ← {form.cleaned_data[key]}"
                               for key in form.changed_data)
            audit(request.user, record, "ویرایش شخص" if person else "ایجاد شخص", detail)
        messages.success(request, "اطلاعات طرف حساب ذخیره شد.")
        return redirect("contact", pk=record.pk)
    return render(request, "simple_form.html", {"title": "ویرایش طرف حساب" if person else "طرف حساب جدید", "form": form})

