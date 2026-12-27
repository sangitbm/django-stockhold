from django import forms
from django.contrib import admin, messages
from django.contrib.admin.utils import flatten_fieldsets

from . import services
from .models import Hold, HoldLine, StockItem, StockMovement


class StockAdminMixin:
    """Adds an "Add stock" box and an "In stock" column to your own product admin."""

    def get_form(self, request, obj=None, change=False, **kwargs):
        base = kwargs.get("form", self.form)
        kwargs["form"] = type(
            base.__name__,
            (base,),
            {
                "add_stock": forms.IntegerField(
                    required=False,
                    label="Add stock",
                    help_text="How many to add. Use a negative number to remove stock.",
                )
            },
        )
        return super().get_form(request, obj, change=change, **kwargs)

    def get_fieldsets(self, request, obj=None):
        fieldsets = list(super().get_fieldsets(request, obj))
        if "add_stock" not in flatten_fieldsets(fieldsets):
            fieldsets.append(("Stock", {"fields": ["add_stock"]}))
        return fieldsets

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        qty = form.cleaned_data.get("add_stock")
        if qty:
            try:
                services.add_stock(obj, qty, f"added by {request.user}"[:100])
            except services.OutOfStock:
                messages.error(
                    request, "Stock not changed: you can't remove that many."
                )

    def get_list_display(self, request):
        return [*super().get_list_display(request), "in_stock"]

    def get_changelist_instance(self, request):
        changelist = super().get_changelist_instance(request)
        products = changelist.result_list
        free = services.available_many(products)
        for product in products:
            product._stockhold_free = free[product.pk]
        return changelist

    @admin.display(description="In stock")
    def in_stock(self, obj):
        if hasattr(obj, "_stockhold_free"):
            return obj._stockhold_free
        return services.available(obj)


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
