from django.db import models

# Create your models here.
from django.conf import settings
from django.db import models


class Vehicle(models.Model):
    SERVICE_CHOICES = (
        ("cold_chain", "Refrigerated cold chain"),
        ("insulated", "Insulated transport"),
        ("ventilated", "Ventilated transport"),
        ("dry_storage", "Dry storage"),
        ("crates", "Reusable produce crates"),
        ("careful_handling", "Careful produce handling"),
        ("secure_packaging", "Secure / water-resistant packaging"),
    )

    class Kind(models.TextChoices):
        BODA = "boda", "Boda boda"
        PICKUP = "pickup", "Pickup"
        CANTER = "canter", "Canter"
        LORRY = "lorry", "Lorry"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vehicles")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    plate = models.CharField(max_length=15, unique=True)
    capacity_kg = models.PositiveIntegerField()
    rate_per_km = models.DecimalField(max_digits=7, decimal_places=2)
    services = models.JSONField(default=list, blank=True)
    service_notes = models.CharField(max_length=300, blank=True)
    is_available = models.BooleanField(default=True)


class DeliveryJob(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ASSIGNED = "assigned", "Assigned"
        IN_TRANSIT = "in_transit", "In transit"
        DELIVERED = "delivered", "Delivered"

    order = models.OneToOneField("marketplace.Order", null=True, blank=True, on_delete=models.CASCADE, related_name="job")
    sample_request = models.OneToOneField(
        "marketplace.SampleRequest", null=True, blank=True, on_delete=models.CASCADE, related_name="job"
    )
    transporter = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    vehicle = models.ForeignKey(Vehicle, null=True, blank=True, on_delete=models.SET_NULL)
    pickup_lat = models.FloatField()
    pickup_lon = models.FloatField()
    drop_lat = models.FloatField()
    drop_lon = models.FloatField()
    distance_km = models.FloatField()
    weight_kg = models.FloatField()
    fee = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    @property
    def produce(self):
        return self.order.produce if self.order_id else self.sample_request.produce

    @property
    def buyer(self):
        return self.order.buyer if self.order_id else self.sample_request.buyer


class JobEvent(models.Model):
    job = models.ForeignKey(DeliveryJob, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(max_length=12)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
