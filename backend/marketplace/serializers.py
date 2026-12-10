from rest_framework import serializers
from logistics.models import Vehicle
from .models import ChatMessage, Order, Payment, Produce, ProductImage, SampleRequest, Settlement


class GenericQuantityInputMixin:
    def to_internal_value(self, data):
        data = data.copy()
        if "quantity" in data and "quantity_kg" not in data:
            data["quantity_kg"] = data.pop("quantity")
        return super().to_internal_value(data)


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "photo", "angle", "color_label", "color_hex", "position", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_photo(self, value):
        if value.size > 8 * 1024 * 1024:
            raise serializers.ValidationError("Each image must be 8 MB or smaller.")
        if value.content_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise serializers.ValidationError("Upload a JPG, PNG, or WebP image.")
        return value

    def validate_color_hex(self, value):
        if value and (len(value) != 7 or not value.startswith("#")):
            raise serializers.ValidationError("Use a color in #RRGGBB format.")
        return value


class ProduceSerializer(GenericQuantityInputMixin, serializers.ModelSerializer):
    farmer_id = serializers.IntegerField(read_only=True)
    farmer_name = serializers.CharField(source="farmer.display_name", read_only=True)
    farmer_county = serializers.CharField(source="farmer.county", read_only=True)
    farmer_verified = serializers.BooleanField(source="farmer.is_verified", read_only=True)
    supplier_type = serializers.CharField(source="farmer.get_role_display", read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)
    farmer_rating = serializers.FloatField(read_only=True, allow_null=True)
    farmer_review_count = serializers.IntegerField(read_only=True)
    quantity = serializers.DecimalField(source="quantity_kg", max_digits=10, decimal_places=2, read_only=True)
    unit_price = serializers.DecimalField(source="price_per_kg", max_digits=8, decimal_places=2, read_only=True)

    class Meta:
        model = Produce
        fields = ["id", "farmer_id", "farmer_name", "farmer_county", "farmer_verified", "supplier_type",
                  "name", "category", "description", "brand_name", "unit", "quantity", "unit_price",
                  "weight_per_unit_kg", "quantity_kg", "price_per_kg",
                  "available_from", "shelf_life_days", "latitude", "longitude", "landmark",
                  "photo_url", "images", "farmer_rating", "farmer_review_count",
                  "is_active", "created_at"]

    def to_internal_value(self, data):
        data = data.copy()
        if "unit_price" in data and "price_per_kg" not in data:
            data["price_per_kg"] = data.pop("unit_price")
        return super().to_internal_value(data)


class OrderSerializer(GenericQuantityInputMixin, serializers.ModelSerializer):
    produce_name = serializers.CharField(source="produce.name", read_only=True)
    unit = serializers.CharField(source="produce.unit", read_only=True)
    seller_name = serializers.CharField(source="produce.farmer.display_name", read_only=True)
    buyer_name = serializers.CharField(source="buyer.display_name", read_only=True)
    buyer_id = serializers.IntegerField(read_only=True)
    quantity = serializers.DecimalField(source="quantity_kg", max_digits=10, decimal_places=2, read_only=True)
    payment_status = serializers.SerializerMethodField()
    payment_batch = serializers.SerializerMethodField()
    total_due = serializers.SerializerMethodField()
    settlement = serializers.SerializerMethodField()
    preferred_vehicle = serializers.PrimaryKeyRelatedField(
        queryset=Vehicle.objects.filter(is_available=True, owner__is_verified=True), required=False, allow_null=True
    )

    class Meta:
        model = Order
        fields = ["id", "produce", "produce_name", "unit", "seller_name", "buyer_id", "buyer_name",
                  "preferred_vehicle", "quantity", "quantity_kg", "total_price", "delivery_fee", "total_due", "status",
                  "payment_status", "payment_batch", "settlement", "delivery_address", "dest_latitude", "dest_longitude",
                  "delivery_code", "created_at"]
        read_only_fields = ["total_price", "delivery_fee", "total_due", "status", "settlement", "delivery_code", "created_at"]

    def validate(self, attrs):
        vehicle = attrs.get("preferred_vehicle")
        quantity = attrs.get("quantity_kg", 0)
        produce = attrs.get("produce")
        weight = quantity * produce.weight_per_unit_kg if produce else quantity
        if vehicle and vehicle.capacity_kg < weight:
            raise serializers.ValidationError({"preferred_vehicle": "This vehicle does not have enough capacity."})
        return attrs

    def get_payment_status(self, instance):
        payments = list(instance.payments.all())
        if any(payment.status == Payment.Status.PAID for payment in payments):
            return Payment.Status.PAID
        return payments[0].status if payments else "unpaid"

    def get_payment_batch(self, instance):
        request = self.context.get("request")
        if not request or request.user.id != instance.buyer_id:
            return None
        batches = list(instance.payment_batches.all())
        if not batches:
            return None
        return {"id": batches[0].id, "status": batches[0].status}

    def get_total_due(self, instance):
        return f"{instance.total_price + instance.delivery_fee:.2f}"

    def get_settlement(self, instance):
        try:
            settlement = instance.settlement
        except Settlement.DoesNotExist:
            return None
        return {
            "status": settlement.status,
            "farmer_amount": settlement.farmer_amount,
            "transporter_amount": settlement.transporter_amount,
        }

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        can_view_handover_code = (
            request
            and request.user.id == instance.buyer_id
            and instance.status in (Order.Status.CONFIRMED, Order.Status.DELIVERED)
            and any(payment.status == Payment.Status.PAID for payment in instance.payments.all())
        )
        if not can_view_handover_code:
            data.pop("delivery_code", None)
        return data


class CartCheckoutItemSerializer(serializers.Serializer):
    produce = serializers.PrimaryKeyRelatedField(queryset=Produce.objects.filter(is_active=True))
    quantity = serializers.DecimalField(max_digits=10, decimal_places=2)
    preferred_vehicle = serializers.PrimaryKeyRelatedField(
        queryset=Vehicle.objects.filter(is_available=True, owner__is_verified=True),
        required=False,
        allow_null=True,
    )


class CartCheckoutSerializer(serializers.Serializer):
    items = CartCheckoutItemSerializer(many=True, min_length=1, max_length=30)
    dest_latitude = serializers.FloatField(min_value=-90, max_value=90)
    dest_longitude = serializers.FloatField(min_value=-180, max_value=180)
    delivery_address = serializers.CharField(max_length=200, required=False, allow_blank=True)

    def validate_items(self, items):
        request = self.context["request"]
        seen = set()
        seller_vehicles = {}
        seller_weights = {}
        for item in items:
            produce = item["produce"]
            quantity = item["quantity"]
            vehicle = item.get("preferred_vehicle")
            if produce.pk in seen:
                raise serializers.ValidationError("Each product can only appear once in the cart.")
            seen.add(produce.pk)
            if quantity <= 0 or quantity > produce.quantity_kg:
                raise serializers.ValidationError(
                    f"Enter a quantity within available stock for {produce.name}."
                )
            if produce.farmer_id == request.user.id:
                raise serializers.ValidationError("You cannot order your own listing.")
            if vehicle:
                if vehicle.capacity_kg < quantity * produce.weight_per_unit_kg:
                    raise serializers.ValidationError(
                        f"The selected vehicle does not have enough capacity for {produce.name}."
                    )
                previous = seller_vehicles.setdefault(produce.farmer_id, vehicle.pk)
                if previous != vehicle.pk:
                    raise serializers.ValidationError(
                        "Choose one transport service for all products from the same seller."
                    )
                seller_weights[produce.farmer_id] = (
                    seller_weights.get(produce.farmer_id, 0)
                    + quantity * produce.weight_per_unit_kg
                )
        vehicles = {
            item["preferred_vehicle"].pk: item["preferred_vehicle"]
            for item in items if item.get("preferred_vehicle")
        }
        for seller_id, weight in seller_weights.items():
            vehicle = vehicles[seller_vehicles[seller_id]]
            if weight > vehicle.capacity_kg:
                raise serializers.ValidationError(
                    "The selected vehicle does not have enough capacity for all products from this seller."
                )
        return items


class SampleRequestSerializer(GenericQuantityInputMixin, serializers.ModelSerializer):
    produce_name = serializers.CharField(source="produce.name", read_only=True)
    unit = serializers.CharField(source="produce.unit", read_only=True)
    supplier_name = serializers.CharField(source="produce.farmer.display_name", read_only=True)
    supplier_verified = serializers.BooleanField(source="produce.farmer.is_verified", read_only=True)
    buyer_name = serializers.CharField(source="buyer.display_name", read_only=True)
    buyer_id = serializers.IntegerField(read_only=True)
    quantity = serializers.DecimalField(source="quantity_kg", max_digits=10, decimal_places=2, read_only=True)
    preferred_vehicle = serializers.PrimaryKeyRelatedField(
        queryset=Vehicle.objects.filter(is_available=True), required=False, allow_null=True
    )

    class Meta:
        model = SampleRequest
        fields = ["id", "produce", "produce_name", "unit", "supplier_name", "supplier_verified",
                  "preferred_vehicle",
                  "buyer_name", "buyer_id", "quantity", "quantity_kg", "status", "delivery_address", "dest_latitude",
                  "dest_longitude", "delivery_code", "created_at"]
        read_only_fields = ["buyer", "status", "delivery_code", "created_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if not request or request.user.id != instance.buyer_id:
            data.pop("delivery_code", None)
        return data

    def validate_quantity_kg(self, value):
        if value <= 0 or value > 2:
            raise serializers.ValidationError("A sample must be more than 0 and no more than 2 listing units.")
        return value

    def validate(self, attrs):
        vehicle = attrs.get("preferred_vehicle")
        produce = attrs.get("produce")
        weight = attrs.get("quantity_kg", 0) * produce.weight_per_unit_kg if produce else 0
        if vehicle and vehicle.capacity_kg < weight:
            raise serializers.ValidationError({"preferred_vehicle": "This vehicle does not have enough capacity."})
        return attrs


class ChatMessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source="sender.display_name", read_only=True)
    produce_name = serializers.CharField(source="produce.name", read_only=True, allow_null=True)

    class Meta:
        model = ChatMessage
        fields = ["id", "buyer", "supplier", "produce", "produce_name", "sender",
                  "sender_name", "body", "created_at"]
        read_only_fields = ["buyer", "supplier", "sender", "created_at"]

    def validate_body(self, value):
        if not value.strip():
            raise serializers.ValidationError("Message cannot be empty.")
        return value.strip()


class ChatThreadSerializer(serializers.ModelSerializer):
    counterpart_id = serializers.SerializerMethodField()
    counterpart_name = serializers.SerializerMethodField()
    counterpart_role = serializers.SerializerMethodField()
    counterpart_verified = serializers.SerializerMethodField()
    produce_name = serializers.CharField(source="produce.name", read_only=True, allow_null=True)
    vehicle_label = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()

    class Meta:
        from .models import ChatThread
        model = ChatThread
        fields = ["id", "counterpart_id", "counterpart_name", "counterpart_role",
                  "counterpart_verified", "produce", "produce_name", "vehicle",
                  "vehicle_label", "last_message", "updated_at"]
        read_only_fields = fields

    def _counterpart(self, thread):
        user = self.context["request"].user
        return thread.participant_two if thread.participant_one_id == user.id else thread.participant_one

    def get_counterpart_id(self, thread):
        return self._counterpart(thread).id

    def get_counterpart_name(self, thread):
        return self._counterpart(thread).display_name

    def get_counterpart_role(self, thread):
        return self._counterpart(thread).get_role_display()

    def get_counterpart_verified(self, thread):
        return self._counterpart(thread).is_verified

    def get_vehicle_label(self, thread):
        if not thread.vehicle_id:
            return ""
        return f"{thread.vehicle.get_kind_display()} · {thread.vehicle.plate}"

    def get_last_message(self, thread):
        message = thread.messages.order_by("-created_at").first()
        return message.body if message else "Start the conversation"


class ReviewSerializer(serializers.ModelSerializer):
    reviewer_name = serializers.CharField(source="reviewer.username", read_only=True)
    reviewee_name = serializers.CharField(source="reviewee.username", read_only=True)

    class Meta:
        from .models import Review
        model = Review
        fields = ["id", "reviewer", "reviewer_name", "reviewee", "reviewee_name",
                  "order", "sample_request", "job", "rating", "comment", "created_at"]
        read_only_fields = ["reviewer", "reviewee", "created_at"]

    def validate_rating(self, value):
        if value < 1 or value > 5:
            raise serializers.ValidationError("Choose a rating from 1 to 5.")
        return value
