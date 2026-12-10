from django.contrib import admin

# Register your models here.
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("ShambaRoute", {"fields": (
            "role", "phone", "county", "town", "latitude", "longitude", "landmark",
            "business_name", "entity_type", "products_or_needs", "capacity_or_volume",
            "vehicle_or_use_case", "directory_rating", "is_directory_visible", "is_verified",
        )}),
    )
    list_display = ("username", "business_name", "role", "county", "is_verified", "is_directory_visible")
    list_filter = ("role", "is_verified", "is_directory_visible")
