from django.contrib import admin

from .models import PasswordResetRequest


@admin.register(PasswordResetRequest)
class PasswordResetRequestAdmin(admin.ModelAdmin):
    list_display = ('identifier', 'requested_at', 'status')
    list_filter = ('status', 'requested_at')
    search_fields = ('identifier',)
    readonly_fields = ('requested_at',)
