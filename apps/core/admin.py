from django.contrib import admin
from .branding import APP_NAME

admin.site.site_header = f"مدیریت کاربران | {APP_NAME}"
admin.site.site_title = f"مدیریت {APP_NAME}"
admin.site.index_title = "کاربران و سطوح دسترسی"

