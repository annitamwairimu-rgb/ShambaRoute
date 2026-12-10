from rest_framework import serializers
from marketplace.models import Settlement
from .models import JobEvent, Vehicle, DeliveryJob


class VehicleSerializer(serializers.ModelSerializer):
    transporter_name = serializers.CharField(source="owner.display_name", read_only=True)
    transporter_county = serializers.CharField(source="owner.county", read_only=True)
    transporter_id = serializers.IntegerField(source="owner.id", read_only=True)
    transporter_phone = serializers.CharField(source="owner.phone", read_only=True, allow_null=True)
    transporter_email = serializers.EmailField(source="owner.email", read_only=True, allow_blank=True)
    transporter_rating = serializers.FloatField(source="owner_rating", read_only=True, allow_null=True)
    review_count = serializers.IntegerField(source="owner_review_count", read_only=True)

    class Meta:
        model = Vehicle
        fields = ["id", "kind", "plate", "capacity_kg", "rate_per_km", "services",
                  "service_notes", "is_available", "transporter_id", "transporter_name",
                  "transporter_county", "transporter_phone", "transporter_email",
                  "transporter_rating", "review_count"]
        read_only_fields = [
            "transporter_id", "transporter_name", "transporter_county", "transporter_phone", "transporter_email",
            "transporter_rating", "review_count",
        ]

    def validate_services(self, value):
        allowed = {key for key, _ in Vehicle.SERVICE_CHOICES}
        if not isinstance(value, list) or any(service not in allowed for service in value):
            raise serializers.ValidationError("Choose supported transport services.")
        return value


class JobEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobEvent
        fields = ["status", "note", "created_at"]


class JobSerializer(serializers.ModelSerializer):
    produce_name = serializers.SerializerMethodField()
    supplier_name = serializers.SerializerMethodField()
    supplier_id = serializers.SerializerMethodField()
    buyer_name = serializers.SerializerMethodField()
    buyer_id = serializers.SerializerMethodField()
    transporter_name = serializers.CharField(source="transporter.display_name", read_only=True)
    vehicle_details = serializers.SerializerMethodField()
    spoilage_risk = serializers.SerializerMethodField()
    settlement = serializers.SerializerMethodField()
    events = JobEventSerializer(many=True, read_only=True)

    class Meta:
        model = DeliveryJob
        fields = ["id", "order", "sample_request", "produce_name", "supplier_name",
                  "supplier_id", "buyer_name", "buyer_id", "transporter_name",
                  "status", "pickup_lat", "pickup_lon",
                  "drop_lat", "drop_lon", "distance_km", "weight_kg", "fee", "vehicle",
                  "vehicle_details", "spoilage_risk", "settlement", "events", "created_at", "completed_at"]

    def get_produce_name(self, job):
        return job.produce.name

    def get_supplier_name(self, job):
        return job.produce.farmer.display_name

    def get_supplier_id(self, job):
        return job.produce.farmer_id

    def get_buyer_name(self, job):
        return job.buyer.display_name

    def get_buyer_id(self, job):
        return job.buyer.id

    def get_vehicle_details(self, job):
        if not job.vehicle_id:
            return None
        return VehicleSerializer(job.vehicle).data

    def get_spoilage_risk(self, job):
        if job.produce.category not in ("fresh_produce", "processed_food"):
            return "not_applicable"
        transit_hours = job.distance_km * 1.3 / 30 + 4
        shelf_hours = job.produce.shelf_life_days * 24
        ratio = transit_hours / shelf_hours
        return "high" if ratio > 0.5 else "medium" if ratio > 0.25 else "low"

    def get_settlement(self, job):
        if not job.order_id:
            return None
        try:
            settlement = job.order.settlement
        except Settlement.DoesNotExist:
            return None
        return {
            "status": settlement.status,
            "farmer_amount": settlement.farmer_amount,
            "transporter_amount": settlement.transporter_amount,
        }
