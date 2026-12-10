from django.shortcuts import render

# Create your views here.
import random
import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from django.db.models import Sum
from django.views.decorators.csrf import csrf_exempt
from rest_framework import viewsets, serializers
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.permissions import role_required
from accounts.models import User
from logistics.models import DeliveryJob, JobEvent
from logistics.utils import haversine_km, estimate_fee
from .models import (
    ChatMessage, ChatThread, Produce, ProductImage, Order, OrderPaymentBatch, Payment, Review,
    SampleRequest, SettlementTransfer,
)
from .serializers import (
    CartCheckoutSerializer, ChatMessageSerializer, ChatThreadSerializer, OrderSerializer, ProduceSerializer,
    ProductImageSerializer, ReviewSerializer, SampleRequestSerializer,
)
from .mpesa import MpesaError, initiate_stk_push, normalize_phone_number
from .settlements import dispatch_pending_settlement, record_settlement_result, create_order_settlement

logger = logging.getLogger(__name__)

SELLER_ROLES = ("farmer", "manufacturer")


def calculate_order_quote(produce, quantity, dest_latitude, dest_longitude, vehicle=None):
    product_total = (quantity * produce.price_per_kg).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    distance = haversine_km(produce.latitude, produce.longitude, dest_latitude, dest_longitude)
    rate = float(vehicle.rate_per_km) if vehicle else 45
    delivery_fee = estimate_fee(distance, rate)
    return product_total, delivery_fee, distance


class ProduceViewSet(viewsets.ModelViewSet):
    serializer_class = ProduceSerializer

    def get_queryset(self):
        params = self.request.query_params
        if params.get("mine") and self.request.user.role in SELLER_ROLES:
            return Produce.objects.filter(farmer=self.request.user, is_active=True).select_related("farmer").prefetch_related("images").annotate(
                farmer_rating=Avg("farmer__received_reviews__rating"),
                farmer_review_count=Count("farmer__received_reviews", distinct=True),
            )
        qs = Produce.objects.filter(is_active=True, quantity_kg__gt=0)
        if params.get("ids") is not None:
            try:
                product_ids = [int(value) for value in params["ids"].split(",")]
            except ValueError as exc:
                raise serializers.ValidationError(
                    {"ids": "Provide a comma-separated list of product IDs."}
                ) from exc
            qs = qs.filter(pk__in=product_ids)
        if params.get("county"):
            qs = qs.filter(farmer__county__iexact=params["county"])
        if params.get("name"):
            qs = qs.filter(name__icontains=params["name"])
        return qs.select_related("farmer").prefetch_related("images").annotate(
            farmer_rating=Avg("farmer__received_reviews__rating"),
            farmer_review_count=Count("farmer__received_reviews", distinct=True),
        )

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [role_required(*SELLER_ROLES)()]
        if self.action == "images" and self.request.method == "POST":
            return [role_required(*SELLER_ROLES)()]
        return super().get_permissions()

    def perform_create(self, serializer):
        serializer.save(farmer=self.request.user)

    def perform_update(self, serializer):
        if serializer.instance.farmer_id != self.request.user.id:
            raise PermissionDenied("This is not your listing.")

    @action(detail=True, methods=["get", "post"], parser_classes=[MultiPartParser, FormParser])
    def images(self, request, pk=None):
        produce = self.get_object()
        if request.method == "GET":
            images = ProductImage.objects.filter(produce=produce)
            return Response(ProductImageSerializer(images, many=True, context=self.get_serializer_context()).data)
        if produce.farmer_id != request.user.id:
            raise PermissionDenied("Only the listing supplier can upload product images.")
        data = request.data.copy()
        data["position"] = data.get("position") or ProductImage.objects.filter(produce=produce).count()
        image_serializer = ProductImageSerializer(data=data, context=self.get_serializer_context())
        image_serializer.is_valid(raise_exception=True)
        image_serializer.save(produce=produce)
        return Response(image_serializer.data, status=201)


class OrderViewSet(viewsets.ModelViewSet):
    serializer_class = OrderSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        u = self.request.user
        qs = Order.objects.select_related("produce", "buyer").prefetch_related("payments", "payment_batches")
        if u.role == "buyer":
            return qs.filter(buyer=u)
        if u.role in SELLER_ROLES:
            return qs.filter(produce__farmer=u)
        if u.role == "admin":
            return qs
        return qs.none()

    def get_permissions(self):
        if self.action == "create":
            return [role_required("buyer")()]
        return super().get_permissions()

    def perform_create(self, serializer):
        values = serializer.validated_data
        quantity = values["quantity_kg"]
        if quantity <= 0:
            raise serializers.ValidationError("Quantity must be positive.")
        if values["produce"].farmer_id == self.request.user.id:
            raise serializers.ValidationError("You cannot order your own listing.")
        with transaction.atomic():
            produce = Produce.objects.select_for_update().get(pk=values["produce"].pk)
            if quantity > produce.quantity_kg:
                raise serializers.ValidationError("Not enough stock available.")
            vehicle = values.get("preferred_vehicle")
            product_total, delivery_fee, _ = calculate_order_quote(
                produce, quantity, values["dest_latitude"], values["dest_longitude"], vehicle,
            )
            serializer.save(
                buyer=self.request.user,
                total_price=product_total,
                delivery_fee=delivery_fee,
                delivery_code=f"{random.randint(0, 9999):04d}",
            )

    @action(detail=False, methods=["post"], permission_classes=[role_required("buyer")])
    def quote(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        quantity = values["quantity_kg"]
        produce = values["produce"]
        if quantity <= 0 or quantity > produce.quantity_kg:
            raise serializers.ValidationError({"quantity": "Enter a quantity within available stock."})
        if produce.farmer_id == request.user.id:
            raise serializers.ValidationError({"produce": "You cannot order your own listing."})
        product_total, delivery_fee, distance = calculate_order_quote(
            produce, quantity, values["dest_latitude"], values["dest_longitude"],
            values.get("preferred_vehicle"),
        )
        return Response({
            "product_total": f"{product_total:.2f}",
            "delivery_fee": delivery_fee,
            "total_due": f"{product_total + delivery_fee:.2f}",
            "distance_km": round(distance, 1),
        })

    @action(detail=False, methods=["post"], permission_classes=[role_required("buyer")])
    def checkout(self, request):
        serializer = CartCheckoutSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        seller_groups = {}

        with transaction.atomic():
            for item in values["items"]:
                produce = Produce.objects.select_for_update().get(pk=item["produce"].pk)
                quantity = item["quantity"]
                if not produce.is_active or quantity > produce.quantity_kg:
                    raise serializers.ValidationError(
                        {"items": f"{produce.name} no longer has the requested quantity available."}
                    )
                vehicle = item.get("preferred_vehicle")
                product_total, delivery_fee, _ = calculate_order_quote(
                    produce, quantity, values["dest_latitude"], values["dest_longitude"], vehicle,
                )
                order = Order.objects.create(
                    buyer=request.user,
                    produce=produce,
                    preferred_vehicle=vehicle,
                    quantity_kg=quantity,
                    total_price=product_total,
                    delivery_fee=delivery_fee,
                    delivery_address=values.get("delivery_address", ""),
                    dest_latitude=values["dest_latitude"],
                    dest_longitude=values["dest_longitude"],
                    delivery_code=f"{random.randint(0, 9999):04d}",
                )
                group = seller_groups.setdefault(produce.farmer_id, {
                    "seller": produce.farmer,
                    "orders": [],
                    "amount": 0,
                })
                group["orders"].append(order)
                group["amount"] += int(product_total) + delivery_fee

            response_groups = []
            for group in seller_groups.values():
                batch = OrderPaymentBatch.objects.create(
                    buyer=request.user,
                    seller=group["seller"],
                    amount=group["amount"],
                )
                batch.orders.set(group["orders"])
                response_groups.append({
                    "batch_id": batch.id,
                    "seller_name": group["seller"].display_name,
                    "amount": batch.amount,
                    "orders": OrderSerializer(
                        group["orders"], many=True, context=self.get_serializer_context(),
                    ).data,
                })
        return Response({"groups": response_groups}, status=201)

    @action(detail=False, methods=["post"], url_path="pay-shipment", permission_classes=[role_required("buyer")])
    def pay_shipment(self, request):
        batch = get_object_or_404(
            OrderPaymentBatch.objects.prefetch_related("orders__payments"),
            pk=request.data.get("batch_id"),
            buyer=request.user,
        )
        if batch.status == OrderPaymentBatch.Status.PAID:
            return Response({"detail": "This seller shipment has already been paid."}, status=400)
        if batch.status == OrderPaymentBatch.Status.INITIATED:
            return Response({"detail": "The M-Pesa prompt is already in progress."}, status=400)
        if batch.orders.filter(status=Order.Status.CANCELLED).exists():
            return Response({"detail": "A cancelled order cannot be included in this payment."}, status=400)
        if batch.orders.filter(payments__status=Payment.Status.PAID).exists():
            return Response({"detail": "An order in this shipment has already been paid separately."}, status=400)
        try:
            phone_number = normalize_phone_number(request.data.get("phone_number", ""))
        except ValueError as exc:
            return Response({"phone_number": str(exc)}, status=400)

        payments = []
        for order in batch.orders.all():
            payments.append(Payment(
                order=order,
                phone_number=phone_number,
                amount=int(order.total_price) + order.delivery_fee,
                status=Payment.Status.INITIATED,
            ))
        Payment.objects.bulk_create(payments)
        batch.phone_number = phone_number
        batch.status = OrderPaymentBatch.Status.INITIATED
        batch.save(update_fields=["phone_number", "status", "updated_at"])
        try:
            result = initiate_stk_push(
                batch,
                phone_number,
                account_reference=f"Shipment{batch.id}",
                transaction_desc=f"ShambaRoute seller {batch.seller_id}",
            )
        except MpesaError as exc:
            batch.status = OrderPaymentBatch.Status.FAILED
            batch.save(update_fields=["status", "updated_at"])
            Payment.objects.filter(
                order__payment_batches=batch, status=Payment.Status.INITIATED,
            ).update(status=Payment.Status.FAILED)
            return Response({"detail": str(exc)}, status=502)

        batch.merchant_request_id = result.get("MerchantRequestID", "")
        batch.checkout_request_id = result["CheckoutRequestID"]
        batch.save(update_fields=["merchant_request_id", "checkout_request_id", "updated_at"])
        return Response({
            "detail": result.get("CustomerMessage") or "M-Pesa prompt sent. Enter your PIN on your phone.",
            "payment_status": batch.status,
        }, status=202)

    @action(detail=True, methods=["post"], permission_classes=[role_required("buyer")])
    def pay(self, request, pk=None):
        order = self.get_object()
        if order.status == Order.Status.CANCELLED:
            return Response({"detail": "Cancelled orders cannot be paid."}, status=400)
        if order.payments.filter(status=Payment.Status.PAID).exists():
            return Response({"detail": "This order is already paid."}, status=400)
        try:
            phone_number = normalize_phone_number(request.data.get("phone_number", ""))
        except ValueError as exc:
            return Response({"phone_number": str(exc)}, status=400)

        try:
            order_total = Decimal(order.total_price)
        except (InvalidOperation, TypeError, ValueError):
            return Response({"detail": "The order amount is invalid."}, status=400)
        product_total = order_total.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        if product_total != order_total:
            order.total_price = product_total
            order.save(update_fields=["total_price"])
        payable_total = product_total + Decimal(order.delivery_fee)
        amount = payable_total.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        if amount < 1:
            return Response({"detail": "An M-Pesa payment must be at least KES 1."}, status=400)

        payment = Payment.objects.create(
            order=order, phone_number=phone_number, amount=int(amount),
        )
        try:
            result = initiate_stk_push(payment, phone_number)
        except MpesaError as exc:
            payment.status = Payment.Status.FAILED
            payment.save(update_fields=["status", "updated_at"])
            return Response({"detail": str(exc)}, status=502)

        payment.merchant_request_id = result.get("MerchantRequestID", "")
        payment.checkout_request_id = result["CheckoutRequestID"]
        payment.save(update_fields=["merchant_request_id", "checkout_request_id", "updated_at"])
        return Response({
            "detail": result.get("CustomerMessage") or "M-Pesa prompt sent. Enter your PIN on your phone.",
            "payment_status": payment.status,
        }, status=202)

    @action(detail=True, methods=["post"], permission_classes=[role_required(*SELLER_ROLES)])
    def confirm(self, request, pk=None):
        order = self.get_object()
        with transaction.atomic():
            produce = Produce.objects.select_for_update().get(pk=order.produce_id)
            if order.status != Order.Status.PENDING:
                return Response({"detail": "Order is not pending."}, status=400)
            if not order.payments.filter(status=Payment.Status.PAID).exists():
                return Response({"detail": "The buyer must complete M-Pesa payment before delivery can be arranged."}, status=400)
            if produce.quantity_kg < order.quantity_kg:
                return Response({"detail": "Not enough stock left."}, status=400)
            produce.quantity_kg -= order.quantity_kg
            produce.save()
            order.status = Order.Status.CONFIRMED
            order.save()
            distance = haversine_km(produce.latitude, produce.longitude,
                                    order.dest_latitude, order.dest_longitude)
            job = DeliveryJob.objects.create(
                order=order, pickup_lat=produce.latitude, pickup_lon=produce.longitude,
                drop_lat=order.dest_latitude, drop_lon=order.dest_longitude,
                distance_km=round(distance, 1),
                weight_kg=float(order.quantity_kg * produce.weight_per_unit_kg),
                fee=order.delivery_fee,
                vehicle=order.preferred_vehicle,
            )
            JobEvent.objects.create(job=job, status=job.status, note="Job created")
        return Response({"detail": "Order confirmed.", "job_id": job.id})


class SampleRequestViewSet(viewsets.ModelViewSet):
    serializer_class = SampleRequestSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        qs = SampleRequest.objects.select_related("produce", "produce__farmer", "buyer")
        if user.role == "buyer":
            return qs.filter(buyer=user)
        if user.role in SELLER_ROLES:
            return qs.filter(produce__farmer=user)
        if user.role == "admin":
            return qs
        return qs.none()

    def get_permissions(self):
        if self.action == "create":
            return [role_required("buyer")()]
        if self.action in ("accept", "decline"):
            return [role_required(*SELLER_ROLES)()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        produce = serializer.validated_data["produce"]
        if produce.farmer_id == request.user.id:
            raise serializers.ValidationError("You cannot request a sample from your own listing.")
        if serializer.validated_data["quantity_kg"] > produce.quantity_kg:
            raise serializers.ValidationError("Not enough stock is available for this sample.")
        sample = serializer.save(buyer=request.user)
        return Response(self.get_serializer(sample).data, status=201)

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        with transaction.atomic():
            sample = get_object_or_404(self.get_queryset().select_for_update(), pk=pk)
            if sample.produce.farmer_id != request.user.id:
                raise PermissionDenied("Only the listing supplier can respond.")
            if sample.status != SampleRequest.Status.REQUESTED:
                return Response({"detail": "This request has already been handled."}, status=400)
            produce = Produce.objects.select_for_update().get(pk=sample.produce_id)
            if produce.quantity_kg < sample.quantity_kg:
                return Response({"detail": "There is not enough stock to fulfil this sample."}, status=400)
            produce.quantity_kg -= sample.quantity_kg
            produce.save()
            sample.status = SampleRequest.Status.ACCEPTED
            sample.delivery_code = f"{random.randint(0, 9999):04d}"
            sample.save()
            distance = haversine_km(produce.latitude, produce.longitude,
                                    sample.dest_latitude, sample.dest_longitude)
            job = DeliveryJob.objects.create(
                sample_request=sample, pickup_lat=produce.latitude, pickup_lon=produce.longitude,
                drop_lat=sample.dest_latitude, drop_lon=sample.dest_longitude,
                distance_km=round(distance, 1),
                weight_kg=float(sample.quantity_kg * produce.weight_per_unit_kg),
                fee=estimate_fee(distance, float(sample.preferred_vehicle.rate_per_km))
                if sample.preferred_vehicle_id else estimate_fee(distance),
                vehicle=sample.preferred_vehicle,
            )
            JobEvent.objects.create(job=job, status=job.status, note="Sample delivery requested")
        return Response({"detail": "Sample accepted. A delivery job is now available.", "job_id": job.id})

    @action(detail=True, methods=["post"])
    def decline(self, request, pk=None):
        sample = self.get_object()
        if sample.produce.farmer_id != request.user.id:
            raise PermissionDenied("Only the listing supplier can respond.")
        if sample.status != SampleRequest.Status.REQUESTED:
            return Response({"detail": "This request has already been handled."}, status=400)
        sample.status = SampleRequest.Status.DECLINED
        sample.save(update_fields=["status"])
        return Response({"detail": "Sample request declined."})


class ChatMessageViewSet(viewsets.ModelViewSet):
    serializer_class = ChatMessageSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        qs = ChatMessage.objects.select_related("buyer", "supplier", "sender", "produce")
        if user.role == "buyer":
            qs = qs.filter(buyer=user)
        elif user.role in SELLER_ROLES:
            qs = qs.filter(supplier=user)
        else:
            return qs.none()
        if self.request.query_params.get("produce"):
            qs = qs.filter(produce_id=self.request.query_params["produce"])
        if self.request.query_params.get("buyer") and user.role in SELLER_ROLES:
            qs = qs.filter(buyer_id=self.request.query_params["buyer"])
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        produce = serializer.validated_data["produce"]
        user = request.user

        if user.role == "buyer":
            buyer, supplier = user, produce.farmer
        elif user.role in SELLER_ROLES and produce.farmer_id == user.id:
            buyer_id = request.data.get("buyer")
            buyer = get_object_or_404(
                User.objects.filter(role="buyer", id=buyer_id)
                .filter(Q(orders__produce=produce) | Q(sample_requests__produce=produce))
                .distinct()
            )
            supplier = user
        else:
            raise PermissionDenied("Only buyers and the listing supplier can message.")

        message = serializer.save(buyer=buyer, supplier=supplier, sender=user)
        return Response(self.get_serializer(message).data, status=201)


class ChatThreadViewSet(viewsets.ModelViewSet):
    serializer_class = ChatThreadSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        return ChatThread.objects.filter(
            Q(participant_one=user) | Q(participant_two=user)
        ).select_related("participant_one", "participant_two", "produce", "vehicle").order_by("-updated_at")

    def get_permissions(self):
        if self.action == "create":
            return [role_required("buyer", *SELLER_ROLES, "transporter")()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        counterpart = get_object_or_404(
            User.objects.filter(role__in=["buyer", *SELLER_ROLES, "transporter"]),
            pk=request.data.get("counterpart_id"),
        )
        if counterpart.id == request.user.id:
            raise serializers.ValidationError({"counterpart_id": "You cannot start a chat with yourself."})
        produce = get_object_or_404(Produce, pk=request.data["produce_id"]) if request.data.get("produce_id") else None
        from logistics.models import Vehicle
        vehicle = get_object_or_404(Vehicle, pk=request.data["vehicle_id"]) if request.data.get("vehicle_id") else None
        if produce and vehicle:
            raise serializers.ValidationError("Choose either a product or a transport service for the conversation.")

        if produce:
            supplier_id = produce.farmer_id
            if request.user.role == "buyer":
                if counterpart.id != supplier_id:
                    raise PermissionDenied("This chat must be with the product supplier.")
            elif request.user.id == supplier_id:
                if counterpart.role != "buyer":
                    raise PermissionDenied("Suppliers can message buyers about their listings.")
            elif counterpart.id != supplier_id:
                raise PermissionDenied("This chat must be between the buyer and product supplier.")

        if vehicle:
            owner_id = vehicle.owner_id
            if request.user.id != owner_id and counterpart.id != owner_id:
                raise PermissionDenied("A transport chat must include the service provider.")
            other = counterpart if request.user.id == owner_id else request.user
            if other.role not in ("buyer", *SELLER_ROLES):
                raise PermissionDenied("Transport chats are for buyers or suppliers and a carrier.")

        if not produce and not vehicle:
            if request.user.role == "buyer" and counterpart.role not in SELLER_ROLES:
                raise PermissionDenied("Buyers can start direct conversations with suppliers.")
            if request.user.role in SELLER_ROLES and counterpart.role != "buyer":
                raise PermissionDenied("Suppliers can start direct conversations with buyers.")
            if request.user.role not in ("buyer", *SELLER_ROLES):
                raise PermissionDenied("Direct conversations are for buyers and suppliers.")

        first_id, second_id = sorted((request.user.id, counterpart.id))
        key = f"{first_id}:{second_id}:p{produce.id if produce else 0}:v{vehicle.id if vehicle else 0}"
        thread, _ = ChatThread.objects.get_or_create(
            conversation_key=key,
            defaults={
                "participant_one_id": first_id,
                "participant_two_id": second_id,
                "produce": produce,
                "vehicle": vehicle,
            },
        )
        return Response(self.get_serializer(thread).data, status=201)

    @action(detail=True, methods=["get", "post"])
    def messages(self, request, pk=None):
        thread = self.get_object()
        if request.user.id not in (thread.participant_one_id, thread.participant_two_id):
            raise PermissionDenied("You are not a participant in this conversation.")
        if request.method == "GET":
            messages = thread.messages.select_related("sender").order_by("created_at")
            return Response(ChatMessageSerializer(messages, many=True, context=self.get_serializer_context()).data)

        body = request.data.get("body", "").strip()
        if not body:
            raise serializers.ValidationError({"body": "Message cannot be empty."})
        if len(body) > 2000:
            raise serializers.ValidationError({"body": "Messages must be 2000 characters or fewer."})
        message = ChatMessage.objects.create(thread=thread, sender=request.user, body=body)
        thread.save(update_fields=["updated_at"])
        return Response(ChatMessageSerializer(message, context=self.get_serializer_context()).data, status=201)


class ReviewViewSet(viewsets.ModelViewSet):
    serializer_class = ReviewSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        qs = Review.objects.select_related("reviewer", "reviewee")
        if self.request.query_params.get("mine"):
            qs = qs.filter(reviewer=self.request.user)
        if self.request.query_params.get("reviewee"):
            qs = qs.filter(reviewee_id=self.request.query_params["reviewee"])
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        attrs = serializer.validated_data
        order = attrs.get("order")
        sample = attrs.get("sample_request")
        job = attrs.get("job")
        if sum(target is not None for target in (order, sample, job)) != 1:
            raise serializers.ValidationError("Review one completed order, sample, or delivery at a time.")

        if order:
            if order.status != Order.Status.DELIVERED or order.buyer_id != request.user.id:
                raise PermissionDenied("Only the buyer can review a delivered order.")
            reviewee = order.produce.farmer
        elif sample:
            if sample.status != SampleRequest.Status.DELIVERED or sample.buyer_id != request.user.id:
                raise PermissionDenied("Only the buyer can review a delivered sample.")
            reviewee = sample.produce.farmer
        else:
            if job.status != DeliveryJob.Status.DELIVERED or not job.transporter_id:
                raise PermissionDenied("Only a completed delivery can be reviewed.")
            if request.user.id not in (job.buyer.id, job.produce.farmer_id):
                raise PermissionDenied("Only the buyer or supplier in this delivery can review the transporter.")
            reviewee = job.transporter

        if order and Review.objects.filter(reviewer=request.user, order=order).exists():
            raise serializers.ValidationError("You already reviewed this order.")
        if sample and Review.objects.filter(reviewer=request.user, sample_request=sample).exists():
            raise serializers.ValidationError("You already reviewed this sample.")
        if job and Review.objects.filter(reviewer=request.user, job=job).exists():
            raise serializers.ValidationError("You already reviewed this delivery.")
        review = serializer.save(reviewer=request.user, reviewee=reviewee)
        return Response(self.get_serializer(review).data, status=201)


@api_view(["GET"])
def price_board(request):
    rows = (Produce.objects.filter(is_active=True, category=Produce.Category.FRESH, unit=Produce.Unit.KG).values("name")
            .annotate(avg_price=Avg("price_per_kg"), total_kg=Sum("quantity_kg"))
            .order_by("name"))
    return Response(list(rows))


@csrf_exempt
@api_view(["POST"])
@permission_classes([AllowAny])
def mpesa_callback(request):
    try:
        callback = request.data["Body"]["stkCallback"]
        checkout_request_id = callback["CheckoutRequestID"]
        result_code = int(callback["ResultCode"])
    except (KeyError, TypeError, ValueError):
        return Response({"detail": "Invalid Daraja callback payload."}, status=400)

    with transaction.atomic():
        try:
            batch = OrderPaymentBatch.objects.select_for_update().get(
                checkout_request_id=checkout_request_id,
            )
        except OrderPaymentBatch.DoesNotExist:
            batch = None

        if batch is not None:
            if batch.status == OrderPaymentBatch.Status.PAID:
                return Response({"ResultCode": 0, "ResultDesc": "Already processed"})
            batch.result_code = result_code
            if result_code != 0:
                batch.status = OrderPaymentBatch.Status.FAILED
                batch.save(update_fields=["result_code", "status", "updated_at"])
                Payment.objects.filter(
                    order__payment_batches=batch,
                    status=Payment.Status.INITIATED,
                ).update(result_code=result_code, status=Payment.Status.FAILED)
                return Response({"ResultCode": 0, "ResultDesc": "Accepted"})

            try:
                items = callback["CallbackMetadata"]["Item"]
                metadata = {item["Name"]: item.get("Value") for item in items if "Name" in item}
                callback_amount = Decimal(str(metadata["Amount"]))
                callback_phone = normalize_phone_number(str(metadata["PhoneNumber"]))
                receipt = str(metadata["MpesaReceiptNumber"])
            except (KeyError, TypeError, ValueError, InvalidOperation):
                logger.warning("Received successful Daraja callback with incomplete shipment payment metadata.")
                return Response({"detail": "Payment callback metadata is incomplete."}, status=400)
            if callback_amount != Decimal(batch.amount) or callback_phone != batch.phone_number:
                logger.warning("Daraja shipment callback amount or phone did not match the stored batch.")
                return Response({"detail": "Payment callback did not match the expected amount and phone."}, status=400)

            batch.status = OrderPaymentBatch.Status.PAID
            batch.mpesa_receipt_number = receipt
            batch.save(update_fields=["result_code", "status", "mpesa_receipt_number", "updated_at"])
            Payment.objects.filter(order__payment_batches=batch).update(
                result_code=result_code,
                status=Payment.Status.PAID,
                mpesa_receipt_number=receipt,
            )
            return Response({"ResultCode": 0, "ResultDesc": "Accepted"})

        try:
            payment = Payment.objects.select_for_update().get(
                checkout_request_id=checkout_request_id,
            )
        except Payment.DoesNotExist:
            logger.warning("Received Daraja callback for an unknown checkout request.")
            return Response({"ResultCode": 0, "ResultDesc": "Accepted"})

        if payment.status == Payment.Status.PAID:
            return Response({"ResultCode": 0, "ResultDesc": "Already processed"})

        payment.result_code = result_code
        if result_code != 0:
            payment.status = Payment.Status.FAILED
            payment.save(update_fields=["result_code", "status", "updated_at"])
            return Response({"ResultCode": 0, "ResultDesc": "Accepted"})

        try:
            items = callback["CallbackMetadata"]["Item"]
            metadata = {item["Name"]: item.get("Value") for item in items if "Name" in item}
            callback_amount = Decimal(str(metadata["Amount"]))
            callback_phone = normalize_phone_number(str(metadata["PhoneNumber"]))
            receipt = str(metadata["MpesaReceiptNumber"])
        except (KeyError, TypeError, ValueError, InvalidOperation):
            logger.warning("Received successful Daraja callback with incomplete payment metadata.")
            return Response({"detail": "Payment callback metadata is incomplete."}, status=400)
        if callback_amount != Decimal(payment.amount) or callback_phone != payment.phone_number:
            logger.warning("Daraja callback amount or phone did not match the stored payment.")
            return Response({"detail": "Payment callback did not match the expected amount and phone."}, status=400)

        payment.status = Payment.Status.PAID
        payment.mpesa_receipt_number = receipt
        payment.save(update_fields=[
            "result_code", "status", "mpesa_receipt_number", "updated_at",
        ])
    return Response({"ResultCode": 0, "ResultDesc": "Accepted"})


@csrf_exempt
@api_view(["POST"])
@permission_classes([AllowAny])
def mpesa_settlement_callback(request):
    callback_result = request.data.get("Result")
    if not isinstance(callback_result, dict):
        logger.warning("Received a Daraja B2C callback without a result payload.")
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})
    try:
        transfer = record_settlement_result(callback_result)
    except (KeyError, TypeError, ValueError):
        logger.warning("Received an invalid Daraja B2C settlement callback.")
        return Response({"detail": "Invalid settlement callback payload."}, status=400)
    if transfer is None:
        logger.warning("Received a B2C callback for an unknown settlement transfer.")
    return Response({"ResultCode": 0, "ResultDesc": "Accepted"})
