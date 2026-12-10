from datetime import date
from django.conf import settings
from django.db import models
from django.db.models import Q


class Produce(models.Model):
    class Category(models.TextChoices):
        FRESH = "fresh_produce", "Fresh produce"
        FOOD = "processed_food", "Processed food"
        TEXTILES = "textiles", "Textiles & fabrics"
        FOOTWEAR = "footwear", "Footwear"
        HOME = "home_goods", "Home & cooking"
        FURNITURE = "furniture", "Furniture & woodwork"
        FUEL = "fuel", "Biofuel & briquettes"
        CRAFTS = "crafts", "Crafts & handmade goods"
        OTHER = "other", "Other Kenyan products"

    class Unit(models.TextChoices):
        KG = "kg", "Kilogram"
        PIECE = "piece", "Piece"
        PAIR = "pair", "Pair"
        METER = "meter", "Meter"
        YARD = "yard", "Yard"
        SET = "set", "Set"
        PACK = "pack", "Pack"
        ROLL = "roll", "Roll"
        SACK = "sack", "Sack"
        CRATE = "crate", "Crate"
        BOX = "box", "Box"
        JAR = "jar", "Jar"

    farmer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="produce")
    name = models.CharField(max_length=80)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.FRESH)
    description = models.TextField(blank=True)
    brand_name = models.CharField(max_length=100, blank=True)
    unit = models.CharField(max_length=12, choices=Unit.choices, default=Unit.KG)
    quantity_kg = models.DecimalField(max_digits=10, decimal_places=2)
    price_per_kg = models.DecimalField(max_digits=8, decimal_places=2)
    weight_per_unit_kg = models.DecimalField(max_digits=8, decimal_places=3, default=1)
    available_from = models.DateField(default=date.today)
    shelf_life_days = models.PositiveIntegerField(default=3)
    latitude = models.FloatField()
    longitude = models.FloatField()
    landmark = models.CharField(max_length=200, blank=True)
    photo_url = models.URLField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.quantity_kg} {self.unit})"


class ProductImage(models.Model):
    class Angle(models.TextChoices):
        FRONT = "front", "Front"
        BACK = "back", "Back"
        SIDE = "side", "Side"
        TOP = "top", "Top"
        PACKAGING = "packaging", "Packaging"
        OTHER = "other", "Other"

    produce = models.ForeignKey(Produce, on_delete=models.CASCADE, related_name="images")
    photo = models.ImageField(upload_to="produce/%Y/%m/")
    angle = models.CharField(max_length=12, choices=Angle.choices, default=Angle.FRONT)
    color_label = models.CharField(max_length=40, blank=True)
    color_hex = models.CharField(max_length=7, blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="orders")
    produce = models.ForeignKey(Produce, on_delete=models.PROTECT, related_name="orders")
    preferred_vehicle = models.ForeignKey(
        "logistics.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="preferred_orders"
    )
    quantity_kg = models.DecimalField(max_digits=10, decimal_places=2)
    total_price = models.DecimalField(max_digits=12, decimal_places=2)
    delivery_fee = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    delivery_address = models.CharField(max_length=200, blank=True)
    dest_latitude = models.FloatField()
    dest_longitude = models.FloatField()
    delivery_code = models.CharField(max_length=4)
    created_at = models.DateTimeField(auto_now_add=True)


class Payment(models.Model):
    class Status(models.TextChoices):
        INITIATED = "initiated", "Initiated"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payments")
    phone_number = models.CharField(max_length=12)
    amount = models.PositiveBigIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.INITIATED)
    merchant_request_id = models.CharField(max_length=100, blank=True)
    checkout_request_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    mpesa_receipt_number = models.CharField(max_length=32, blank=True)
    result_code = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class OrderPaymentBatch(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        INITIATED = "initiated", "Initiated"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="order_payment_batches")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="seller_payment_batches")
    orders = models.ManyToManyField(Order, related_name="payment_batches")
    amount = models.PositiveBigIntegerField()
    phone_number = models.CharField(max_length=12, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    merchant_request_id = models.CharField(max_length=100, blank=True)
    checkout_request_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    mpesa_receipt_number = models.CharField(max_length=32, blank=True)
    result_code = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class Settlement(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        PARTIAL = "partial", "Partially paid"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="settlement")
    farmer_amount = models.PositiveIntegerField()
    transporter_amount = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class SettlementTransfer(models.Model):
    class Beneficiary(models.TextChoices):
        FARMER = "farmer", "Farmer"
        TRANSPORTER = "transporter", "Transporter"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        INITIATED = "initiated", "Initiated"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    settlement = models.ForeignKey(Settlement, on_delete=models.CASCADE, related_name="transfers")
    beneficiary = models.CharField(max_length=12, choices=Beneficiary.choices)
    amount = models.PositiveIntegerField()
    phone_number = models.CharField(max_length=12, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    conversation_id = models.CharField(max_length=100, blank=True, unique=True, null=True)
    originator_conversation_id = models.CharField(max_length=100, blank=True)
    transaction_id = models.CharField(max_length=32, blank=True)
    result_description = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["settlement", "beneficiary"], name="one_settlement_transfer_per_beneficiary"),
        ]


class SampleRequest(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        IN_TRANSIT = "in_transit", "In transit"
        DELIVERED = "delivered", "Delivered"

    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sample_requests")
    produce = models.ForeignKey(Produce, on_delete=models.PROTECT, related_name="sample_requests")
    preferred_vehicle = models.ForeignKey(
        "logistics.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="preferred_samples"
    )
    quantity_kg = models.DecimalField(max_digits=7, decimal_places=2, default=1)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.REQUESTED)
    delivery_address = models.CharField(max_length=200, blank=True)
    dest_latitude = models.FloatField()
    dest_longitude = models.FloatField()
    delivery_code = models.CharField(max_length=4, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ChatMessage(models.Model):
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="buyer_messages")
    supplier = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="supplier_messages")
    produce = models.ForeignKey(Produce, null=True, blank=True, on_delete=models.CASCADE, related_name="messages")
    thread = models.ForeignKey("ChatThread", null=True, blank=True, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_marketplace_messages")
    body = models.CharField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class ChatThread(models.Model):
    participant_one = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="threads_as_one")
    participant_two = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="threads_as_two")
    produce = models.ForeignKey(Produce, null=True, blank=True, on_delete=models.SET_NULL, related_name="chat_threads")
    vehicle = models.ForeignKey("logistics.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="chat_threads")
    conversation_key = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class Review(models.Model):
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="written_reviews")
    reviewee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="received_reviews")
    order = models.OneToOneField(Order, null=True, blank=True, on_delete=models.CASCADE, related_name="supplier_review")
    sample_request = models.OneToOneField(
        SampleRequest, null=True, blank=True, on_delete=models.CASCADE, related_name="supplier_review"
    )
    job = models.ForeignKey("logistics.DeliveryJob", null=True, blank=True, on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(order__isnull=False, sample_request__isnull=True, job__isnull=True)
                    | Q(order__isnull=True, sample_request__isnull=False, job__isnull=True)
                    | Q(order__isnull=True, sample_request__isnull=True, job__isnull=False)
                ),
                name="review_has_exactly_one_target",
            ),
            models.UniqueConstraint(fields=["reviewer", "job"], name="one_job_review_per_user"),
        ]
