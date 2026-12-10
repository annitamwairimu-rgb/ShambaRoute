from django.shortcuts import render

# Create your views here.
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from django.conf import settings
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from accounts.permissions import role_required
from marketplace.models import Order, Payment, Produce
from .models import Vehicle, DeliveryJob, JobEvent
from .serializers import VehicleSerializer, JobSerializer
from .utils import haversine_km
from .utils import estimate_fee


def required_services(produce):
    if produce.category in ("fresh_produce", "processed_food"):
        required = []
        if produce.shelf_life_days <= 3:
            required.append("cold_chain")
        elif produce.shelf_life_days <= 7:
            required.append("insulated")
        product_name = produce.name.lower()
        if produce.category == "fresh_produce" and any(
            name in product_name for name in ("potato", "onion", "garlic")
        ):
            required.extend(["ventilated", "dry_storage"])
        required.extend(["careful_handling", "crates"])
        return required
    return ["dry_storage", "secure_packaging", "careful_handling"]


class VehicleViewSet(viewsets.ModelViewSet):
    serializer_class = VehicleSerializer
    permission_classes = [role_required("transporter")]

    def get_queryset(self):
        return Vehicle.objects.filter(owner=self.request.user)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    @action(detail=False, methods=["get"], permission_classes=[role_required("buyer")])
    def recommendations(self, request):
        produce = get_object_or_404(Produce, pk=request.query_params.get("produce"))

        try:
            quantity = float(request.query_params.get("quantity_kg", 0) or 0)
        except ValueError:
            return Response({"detail": "Enter a valid load quantity."}, status=400)
        if quantity < 0:
            return Response({"detail": "Load quantity cannot be negative."}, status=400)
        if quantity == 0:
            quantity = min(1.0, float(produce.quantity_kg))
        load_weight_kg = quantity * float(produce.weight_per_unit_kg)
        destination_lat = request.user.latitude
        destination_lon = request.user.longitude
        if destination_lat is None or destination_lon is None:
            return Response({"detail": "Add your delivery location to your profile to get transport matches."}, status=400)

        needs = required_services(produce)

        distance = haversine_km(produce.latitude, produce.longitude, destination_lat, destination_lon)
        vehicles = Vehicle.objects.filter(is_available=True, owner__is_verified=True).select_related("owner").annotate(
            owner_rating=Avg("owner__received_reviews__rating"),
            owner_review_count=Count("owner__received_reviews", distinct=True),
        )
        matches = []
        for vehicle in vehicles:
            if vehicle.capacity_kg < load_weight_kg:
                continue
            matched = [service for service in needs if service in vehicle.services]
            match_pct = round(len(matched) / len(needs) * 100) if needs else 100
            matches.append({
                **VehicleSerializer(vehicle).data,
                "matched_services": matched,
                "required_services": needs,
                "match_percent": match_pct,
                "estimated_fee": estimate_fee(distance, float(vehicle.rate_per_km)),
                "distance_km": round(distance, 1),
            })
        matches.sort(key=lambda item: (-item["match_percent"], item["estimated_fee"]))
        return Response(matches)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[role_required("buyer", "farmer", "manufacturer", "transporter")],
    )
    def catalog(self, request):
        vehicles = Vehicle.objects.filter(is_available=True, owner__is_verified=True).select_related("owner").annotate(
            owner_rating=Avg("owner__received_reviews__rating"),
            owner_review_count=Count("owner__received_reviews", distinct=True),
        )
        county = request.query_params.get("county")
        if county:
            vehicles = vehicles.filter(owner__county__iexact=county)
        produce = None
        if request.query_params.get("produce"):
            produce = get_object_or_404(Produce, pk=request.query_params["produce"])
        destination_latitude = request.query_params.get("dest_latitude")
        destination_longitude = request.query_params.get("dest_longitude")
        if (destination_latitude is None) != (destination_longitude is None):
            return Response({"detail": "Provide both destination coordinates."}, status=400)
        if destination_latitude is not None:
            try:
                destination_latitude = float(destination_latitude)
                destination_longitude = float(destination_longitude)
            except ValueError:
                return Response({"detail": "Enter valid destination coordinates."}, status=400)
            if not -90 <= destination_latitude <= 90 or not -180 <= destination_longitude <= 180:
                return Response({"detail": "Destination coordinates are out of range."}, status=400)
        try:
            quantity = float(request.query_params.get("quantity_kg", 0) or 0)
        except ValueError:
            return Response({"detail": "Enter a valid load quantity."}, status=400)
        results = []
        load_weight_kg = quantity * float(produce.weight_per_unit_kg) if produce else quantity
        for vehicle in vehicles:
            if quantity and vehicle.capacity_kg < load_weight_kg:
                continue
            item = VehicleSerializer(vehicle).data
            if produce:
                needs = required_services(produce)
                matched = [service for service in needs if service in vehicle.services]
                item["required_services"] = needs
                item["matched_services"] = matched
                item["match_percent"] = round(len(matched) / len(needs) * 100)
                destination = (
                    (destination_latitude, destination_longitude)
                    if destination_latitude is not None
                    else (request.user.latitude, request.user.longitude)
                )
                if destination[0] is not None and destination[1] is not None:
                    distance = haversine_km(
                        produce.latitude, produce.longitude,
                        destination[0], destination[1],
                    )
                    item["distance_km"] = round(distance, 1)
                    item["estimated_fee"] = estimate_fee(distance, float(vehicle.rate_per_km))
            results.append(item)
        if produce:
            results.sort(key=lambda item: (-item.get("match_percent", 0), item.get("estimated_fee", float("inf"))))
        return Response(results)


class JobViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = JobSerializer

    def get_queryset(self):
        u = self.request.user
        qs = DeliveryJob.objects.select_related("order", "order__produce")
        if u.role == "transporter":
            if not u.is_verified:
                return qs.none()
            if self.request.query_params.get("mine"):
                return qs.filter(transporter=u)
            return qs.filter(status=DeliveryJob.Status.OPEN).filter(
                Q(vehicle__isnull=True) | Q(vehicle__owner=u)
            ).filter(
                Q(order__isnull=True) | Q(order__payments__status=Payment.Status.PAID)
            ).distinct()
        if u.role == "admin":
            return qs
        if u.role in ("farmer", "manufacturer"):
            return qs.filter(Q(order__produce__farmer=u) | Q(sample_request__produce__farmer=u))
        if u.role == "buyer":
            return qs.filter(Q(order__buyer=u) | Q(sample_request__buyer=u))
        return qs.none()

    @action(detail=False, methods=["get"], permission_classes=[role_required("transporter")])
    def return_matches(self, request):
        if not request.user.is_verified:
            raise PermissionDenied("Only verified transporters can view delivery jobs.")
        vehicle = get_object_or_404(
            Vehicle.objects.filter(owner=request.user, is_available=True),
            pk=request.query_params.get("vehicle"),
        )
        last_delivery = DeliveryJob.objects.filter(
            transporter=request.user,
            status=DeliveryJob.Status.DELIVERED,
            completed_at__isnull=False,
        ).order_by("-completed_at").first()
        if last_delivery is None:
            return Response([])

        radius_km = getattr(settings, "RETURN_MATCH_RADIUS_KM", 25)
        candidates = DeliveryJob.objects.filter(
            status=DeliveryJob.Status.OPEN,
            order__payments__status=Payment.Status.PAID,
        ).filter(
            Q(vehicle__isnull=True) | Q(vehicle=vehicle)
        ).select_related(
            "order", "order__produce", "order__produce__farmer", "order__buyer",
        ).distinct()
        matches = []
        for job in candidates:
            if job.weight_kg > vehicle.capacity_kg:
                continue
            pickup_distance = haversine_km(
                last_delivery.drop_lat, last_delivery.drop_lon, job.pickup_lat, job.pickup_lon,
            )
            if pickup_distance > radius_km:
                continue
            item = JobSerializer(job, context=self.get_serializer_context()).data
            item["pickup_distance_km"] = round(pickup_distance, 1)
            item["return_route_km"] = round(pickup_distance + job.distance_km, 1)
            item["return_match_radius_km"] = radius_km
            matches.append(item)
        matches.sort(key=lambda item: (item["pickup_distance_km"], item["fee"]))
        return Response(matches)

    @action(detail=True, methods=["post"], permission_classes=[role_required("transporter")])
    def accept(self, request, pk=None):
        if not request.user.is_verified:
            raise PermissionDenied("Only verified transporters can accept delivery jobs.")
        with transaction.atomic():
            job = get_object_or_404(DeliveryJob.objects.select_for_update(), pk=pk)
            vehicle = get_object_or_404(Vehicle, pk=request.data.get("vehicle_id"), owner=request.user)
            if job.status != DeliveryJob.Status.OPEN:
                return Response({"detail": "Job is no longer open."}, status=400)
            if job.order_id and not job.order.payments.filter(status=Payment.Status.PAID).exists():
                return Response({"detail": "This order has not been paid."}, status=400)
            if job.vehicle_id and job.vehicle_id != vehicle.id:
                return Response({"detail": "The buyer selected a different transport service."}, status=400)
            if vehicle.capacity_kg < job.weight_kg:
                return Response({"detail": "Vehicle is too small for this load."}, status=400)
            job.transporter = request.user
            job.vehicle = vehicle
            job.status = DeliveryJob.Status.ASSIGNED
            job.save()
            JobEvent.objects.create(job=job, status=job.status, note="Accepted")
        return Response({"detail": "Job accepted."})

    @action(detail=True, methods=["post"], permission_classes=[role_required("transporter")])
    def update_status(self, request, pk=None):
        if not request.user.is_verified:
            raise PermissionDenied("Only verified transporters can update delivery jobs.")
        new_status = request.data.get("status")
        settlement = None
        with transaction.atomic():
            job = get_object_or_404(
                DeliveryJob.objects.select_for_update().select_related("order__produce__farmer"),
                pk=pk,
                transporter=request.user,
            )
            S = DeliveryJob.Status
            allowed_next = {S.ASSIGNED: S.IN_TRANSIT, S.IN_TRANSIT: S.DELIVERED}
            if allowed_next.get(job.status) != new_status:
                return Response({"detail": "Invalid status change."}, status=400)
            if new_status == S.IN_TRANSIT and job.sample_request_id:
                job.sample_request.status = "in_transit"
                job.sample_request.save(update_fields=["status"])
            if new_status == S.DELIVERED:
                delivery_code = job.order.delivery_code if job.order_id else job.sample_request.delivery_code
                if request.data.get("code") != delivery_code:
                    return Response({"detail": "Wrong delivery code."}, status=400)
                if job.order_id:
                    if not job.order.payments.filter(status=Payment.Status.PAID).exists():
                        return Response({"detail": "This order has not been paid."}, status=400)
                    job.order.status = Order.Status.DELIVERED
                    job.order.save()
                else:
                    job.sample_request.status = "delivered"
                    job.sample_request.save(update_fields=["status"])
            job.status = new_status
            if new_status == S.DELIVERED:
                job.completed_at = timezone.now()
            job.save()
            JobEvent.objects.create(job=job, status=new_status, note=request.data.get("note", ""))
            if new_status == S.DELIVERED and job.order_id:
                from marketplace.settlements import create_order_settlement
                settlement = create_order_settlement(job.order, request.user)
        if settlement:
            from marketplace.settlements import dispatch_pending_settlement
            settlement = dispatch_pending_settlement(settlement)
            detail = (
                "Delivery confirmed. M-Pesa settlement is pending disbursement."
                if settlement.status == "pending"
                else f"Delivery confirmed. Settlement status: {settlement.get_status_display()}."
            )
            return Response({"detail": detail, "settlement_status": settlement.status})
        return Response({"detail": f"Status is now {new_status}."})
