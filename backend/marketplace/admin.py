from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import ChatThread, Order, Produce, ProductImage, Review, Settlement, SettlementTransfer


@admin.register(Produce)
class ProduceAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "farmer", "quantity_kg", "unit", "price_per_kg", "is_active")
admin.site.register(Order)
admin.site.register(ProductImage)
admin.site.register(ChatThread)
admin.site.register(Review)
admin.site.register(Settlement)
admin.site.register(SettlementTransfer)
