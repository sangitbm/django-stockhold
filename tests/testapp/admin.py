from django.contrib import admin

from stockhold.admin import StockAdminMixin

from .models import LabelledProduct, Product


@admin.register(Product)
class ProductAdmin(StockAdminMixin, admin.ModelAdmin):
    pass


@admin.register(LabelledProduct)
class LabelledProductAdmin(StockAdminMixin, admin.ModelAdmin):
    fields = ["name"]
    list_display = ["name"]
    list_per_page = 10
