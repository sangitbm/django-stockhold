from django import forms
from django.contrib import admin, messages

from . import services
from .models import Hold, HoldLine, StockItem, StockMovement


class ReadOnlyMixin:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class StockMovementInline(ReadOnlyMixin, admin.TabularInline):
    model = StockMovement
    fields = ["created_at", "reason", "on_hand_change", "reserved_change", "hold"]
    readonly_fields = fields
    extra = 0


class HoldLineInline(ReadOnlyMixin, admin.TabularInline):
    model = HoldLine
    extra = 0


class StockItemForm(forms.ModelForm):
    adjust_by = forms.IntegerField(
        required=False,
        help_text="Stock to add. Use a negative number to remove stock.",
    )

    class Meta:
        model = StockItem
        fields = ["content_type", "object_id"]


@admin.register(StockItem)
class StockItemAdmin(admin.ModelAdmin):
    form = StockItemForm
    list_display = ["__str__", "on_hand", "reserved", "available"]
    readonly_fields = ["on_hand", "reserved"]
    inlines = [StockMovementInline]

    def get_readonly_fields(self, request, obj=None):
        fields = list(self.readonly_fields)
        return fields + ["content_type", "object_id"] if obj else fields

    def save_model(self, request, obj, form, change):
        # Never save an existing item here: the numbers on the page may be old.
        if not change:
            super().save_model(request, obj, form, change)
        qty = form.cleaned_data.get("adjust_by")
        if qty:
            try:
                services.adjust(obj, qty, f"adjusted by {request.user}"[:100])
            except services.OutOfStock:
                messages.error(
                    request, "Stock not changed: that would remove reserved stock."
                )


@admin.register(Hold)
class HoldAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ["id", "status", "created_at", "expires_at"]
    list_filter = ["status"]
    inlines = [HoldLineInline]
