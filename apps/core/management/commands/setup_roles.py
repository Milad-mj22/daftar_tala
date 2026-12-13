from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create or refresh the default Zarrin permission groups."

    def handle(self, *args, **options):
        apps = ["core", "contacts", "units", "gold", "conversions", "inventory", "invoices", "settlements", "accounting"]
        permissions = Permission.objects.filter(content_type__app_label__in=apps)
        reads = [item for item in permissions if item.codename.startswith("view_")]
        writes = {
            "add_contact", "change_contact", "add_invoice", "add_settlement", "add_conversion", "add_movement",
        }
        manager_writes = writes | {
            "change_shop", "add_unit", "change_unit", "add_purity", "change_purity",
            "add_method", "change_method", "add_chargetype", "change_chargetype",
            "change_stockquote", "change_movement", "add_entry", "void_invoice", "void_settlement", "add_fiscalyear",
            "change_fiscalyear",
        }
        groups = {
            "مشاهده‌گر": reads,
            "اپراتور": reads + [item for item in permissions if item.codename in writes],
            "مدیر مالی": reads + [item for item in permissions if item.codename in manager_writes],
        }
        for name, assigned in groups.items():
            group, _ = Group.objects.get_or_create(name=name)
            group.permissions.set(assigned)
        self.stdout.write(self.style.SUCCESS("Default roles configured."))

