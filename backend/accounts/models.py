from django.db import models

# Create your models here.
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        FARMER = "farmer", "Farmer"
        MANUFACTURER = "manufacturer", "Manufacturer / artisan"
        BUYER = "buyer", "Buyer"
        TRANSPORTER = "transporter", "Transporter"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.FARMER)
    phone = models.CharField(max_length=20, unique=True, null=True, blank=True)
    county = models.CharField(max_length=60, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    landmark = models.CharField(max_length=200, blank=True)
    is_verified = models.BooleanField(default=False)
    business_name = models.CharField(max_length=180, blank=True)
    entity_type = models.CharField(max_length=100, blank=True)
    town = models.CharField(max_length=100, blank=True)
    products_or_needs = models.TextField(blank=True)
    capacity_or_volume = models.CharField(max_length=100, blank=True)
    vehicle_or_use_case = models.TextField(blank=True)
    directory_rating = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    is_directory_visible = models.BooleanField(default=False)

    @property
    def display_name(self):
        return self.business_name or self.get_full_name() or self.username
