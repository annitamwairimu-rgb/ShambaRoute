import io
from decimal import Decimal
from django.utils import timezone
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from unittest.mock import patch
from rest_framework.test import APITestCase
from accounts.models import User
from logistics.models import DeliveryJob, Vehicle
from marketplace.models import Order, OrderPaymentBatch, Payment, Produce, ProductImage, Settlement, SettlementTransfer


class OrderFlowTest(APITestCase):
    def setUp(self):
        self.farmer = User.objects.create_user("f1", password="Pass12345", role="farmer",
                                               latitude=-1.17, longitude=36.83, is_verified=True)
        self.buyer = User.objects.create_user("b1", password="Pass12345", role="buyer",
                                              latitude=-1.28, longitude=36.82)
        self.trans = User.objects.create_user("t1", password="Pass12345", role="transporter", is_verified=True)
        self.produce = Produce.objects.create(farmer=self.farmer, name="Tomatoes",
                                              quantity_kg=500, price_per_kg=60,
                                              latitude=-1.17, longitude=36.83)
        self.vehicle = Vehicle.objects.create(owner=self.trans, kind="pickup",
                                              plate="KTEST1", capacity_kg=1000,
                                              rate_per_km=45,
                                              services=["cold_chain", "crates", "careful_handling"])

    def test_full_flow(self):
        self.client.force_authenticate(self.buyer)
        r = self.client.post("/api/orders/", {
            "produce": self.produce.id, "quantity_kg": "200",
            "dest_latitude": -1.28, "dest_longitude": 36.82,
            "delivery_address": "Test"}, format="json")
        self.assertEqual(r.status_code, 201)
        order_id = r.data["id"]
        code = Order.objects.get(pk=order_id).delivery_code
        order = Order.objects.get(pk=order_id)
        Payment.objects.create(
            order=order, phone_number="254712345678",
            amount=order.total_price + order.delivery_fee, status=Payment.Status.PAID,
        )

        self.client.force_authenticate(self.farmer)
        r = self.client.post(f"/api/orders/{order_id}/confirm/")
        self.assertEqual(r.status_code, 200)
        job_id = r.data["job_id"]

        self.client.force_authenticate(self.trans)
        r = self.client.post(f"/api/jobs/{job_id}/accept/",
                             {"vehicle_id": self.vehicle.id}, format="json")
        self.assertEqual(r.status_code, 200)
        r = self.client.post(f"/api/jobs/{job_id}/update_status/",
                             {"status": "in_transit"}, format="json")
        self.assertEqual(r.status_code, 200)
        r = self.client.post(f"/api/jobs/{job_id}/update_status/",
                             {"status": "delivered", "code": "0000x"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f"/api/jobs/{job_id}/update_status/",
                             {"status": "delivered", "code": code}, format="json")
        self.assertEqual(r.status_code, 200)
        settlement = Settlement.objects.get(order=order)
        self.assertEqual(settlement.status, Settlement.Status.PENDING)
        self.assertEqual(settlement.farmer_amount, order.total_price)
        self.assertEqual(settlement.transporter_amount, order.delivery_fee)
        self.assertEqual(settlement.transfers.count(), 2)

    def test_cannot_order_more_than_stock(self):
        self.client.force_authenticate(self.buyer)
        r = self.client.post("/api/orders/", {
            "produce": self.produce.id, "quantity_kg": "9999",
            "dest_latitude": -1.28, "dest_longitude": 36.82}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_produce_list_returns_only_requested_cart_ids(self):
        second_produce = Produce.objects.create(
            farmer=self.farmer, name="Potatoes", quantity_kg=100,
            price_per_kg=40, latitude=-1.17, longitude=36.83,
        )
        self.client.force_authenticate(self.buyer)

        response = self.client.get(
            "/api/produce/",
            {"ids": f"{self.produce.id},{second_produce.id}"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [item["id"] for item in response.data],
            [self.produce.id, second_produce.id],
        )

    def test_produce_list_rejects_invalid_cart_ids(self):
        self.client.force_authenticate(self.buyer)

        response = self.client.get("/api/produce/", {"ids": "not-an-id"})

        self.assertEqual(response.status_code, 400)

    def test_seeded_csv_sellers_have_listings_in_the_marketplace(self):
        from django.core.management import call_command

        call_command("seed", verbosity=0, stdout=io.StringIO())
        self.client.force_authenticate(self.buyer)

        response = self.client.get("/api/produce/")

        self.assertEqual(response.status_code, 200)
        listed_seller_ids = {
            item["farmer_id"]
            for item in response.data
            if item["farmer_name"]
        }
        demo_seller_ids = set(
            User.objects.filter(username__in=[
                "SEL-001", "SEL-002", "SEL-003", "SEL-004", "SEL-005", "SEL-006",
            ]).values_list("id", flat=True)
        )
        self.assertEqual(demo_seller_ids - listed_seller_ids, set())

    def test_seller_cannot_confirm_an_unpaid_order(self):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=10, total_price=600,
            delivery_fee=300, dest_latitude=-1.28, dest_longitude=36.82, delivery_code="1234",
        )
        self.client.force_authenticate(self.farmer)

        response = self.client.post(f"/api/orders/{order.id}/confirm/")

        self.assertEqual(response.status_code, 400)
        self.assertFalse(DeliveryJob.objects.filter(order=order).exists())
        self.produce.refresh_from_db()
        self.assertEqual(self.produce.quantity_kg, 500)

    def test_order_quote_and_stk_payment_include_delivery_fee(self):
        self.client.force_authenticate(self.buyer)
        quote = self.client.post("/api/orders/quote/", {
            "produce": self.produce.id,
            "quantity": "2",
            "dest_latitude": self.buyer.latitude,
            "dest_longitude": self.buyer.longitude,
        }, format="json")

        self.assertEqual(quote.status_code, 200)
        self.assertEqual(
            Decimal(quote.data["total_due"]),
            Decimal(quote.data["product_total"]) + Decimal(quote.data["delivery_fee"]),
        )

    @patch("marketplace.views.initiate_stk_push")
    def test_cart_checkout_groups_seller_orders_into_one_payment_prompt(self, initiate_stk_push):
        second_produce = Produce.objects.create(
            farmer=self.farmer, name="Potatoes", quantity_kg=100,
            price_per_kg=40, latitude=-1.17, longitude=36.83,
        )
        self.client.force_authenticate(self.buyer)
        checkout = self.client.post("/api/orders/checkout/", {
            "items": [
                {"produce": self.produce.id, "quantity": "2", "preferred_vehicle": self.vehicle.id},
                {"produce": second_produce.id, "quantity": "3", "preferred_vehicle": self.vehicle.id},
            ],
            "dest_latitude": -1.28,
            "dest_longitude": 36.82,
            "delivery_address": "Thika, Kiambu",
        }, format="json")

        self.assertEqual(checkout.status_code, 201)
        self.assertEqual(len(checkout.data["groups"]), 1)
        group = checkout.data["groups"][0]
        self.assertEqual(len(group["orders"]), 2)
        batch = OrderPaymentBatch.objects.get(pk=group["batch_id"])
        self.assertEqual(batch.orders.count(), 2)
        self.assertEqual(group["orders"][0]["payment_batch"]["id"], batch.id)

        initiate_stk_push.return_value = {
            "CheckoutRequestID": "ws_CO_cart_123",
            "MerchantRequestID": "merchant_cart_123",
            "CustomerMessage": "Cart payment prompt sent",
        }
        payment_response = self.client.post("/api/orders/pay-shipment/", {
            "batch_id": batch.id,
            "phone_number": "0712345678",
        }, format="json")

        self.assertEqual(payment_response.status_code, 202)
        batch.refresh_from_db()
        self.assertEqual(batch.status, OrderPaymentBatch.Status.INITIATED)
        self.assertEqual(batch.checkout_request_id, "ws_CO_cart_123")
        self.assertEqual(Payment.objects.filter(order__payment_batches=batch).count(), 2)
        initiate_stk_push.assert_called_once()

        callback = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": batch.checkout_request_id,
                    "ResultCode": 0,
                    "CallbackMetadata": {"Item": [
                        {"Name": "Amount", "Value": batch.amount},
                        {"Name": "MpesaReceiptNumber", "Value": "QABCART123"},
                        {"Name": "PhoneNumber", "Value": 254712345678},
                    ]},
                },
            },
        }
        callback_response = self.client.post("/api/payments/callback/", callback, format="json")

        self.assertEqual(callback_response.status_code, 200)
        batch.refresh_from_db()
        self.assertEqual(batch.status, OrderPaymentBatch.Status.PAID)
        self.assertEqual(
            Payment.objects.filter(order__payment_batches=batch, status=Payment.Status.PAID).count(),
            2,
        )

    def test_cart_checkout_rejects_vehicle_too_small_for_seller_group(self):
        self.vehicle.capacity_kg = 5
        self.vehicle.save(update_fields=["capacity_kg"])
        second_produce = Produce.objects.create(
            farmer=self.farmer, name="Potatoes", quantity_kg=100,
            price_per_kg=40, latitude=-1.17, longitude=36.83,
        )
        self.client.force_authenticate(self.buyer)

        response = self.client.post("/api/orders/checkout/", {
            "items": [
                {"produce": self.produce.id, "quantity": "3", "preferred_vehicle": self.vehicle.id},
                {"produce": second_produce.id, "quantity": "3", "preferred_vehicle": self.vehicle.id},
            ],
            "dest_latitude": -1.28,
            "dest_longitude": 36.82,
        }, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Order.objects.filter(buyer=self.buyer).count(), 0)

    def test_order_total_rounds_to_nearest_shilling_and_half_up(self):
        self.client.force_authenticate(self.buyer)
        self.produce.price_per_kg = "70.49"
        self.produce.save(update_fields=["price_per_kg"])

        rounded_down = self.client.post("/api/orders/", {
            "produce": self.produce.id, "quantity_kg": "1",
            "dest_latitude": -1.28, "dest_longitude": 36.82,
        }, format="json")
        self.assertEqual(rounded_down.status_code, 201)
        self.assertEqual(rounded_down.data["total_price"], "70.00")
        self.assertGreater(rounded_down.data["delivery_fee"], 0)
        self.assertEqual(
            Decimal(rounded_down.data["total_due"]),
            Decimal(rounded_down.data["total_price"]) + Decimal(rounded_down.data["delivery_fee"]),
        )

        self.produce.price_per_kg = "70.50"
        self.produce.save(update_fields=["price_per_kg"])
        rounded_up = self.client.post("/api/orders/", {
            "produce": self.produce.id, "quantity_kg": "1",
            "dest_latitude": -1.28, "dest_longitude": 36.82,
        }, format="json")
        self.assertEqual(rounded_up.status_code, 201)
        self.assertEqual(rounded_up.data["total_price"], "71.00")

    def test_buyer_order_is_visible_to_its_seller_with_buyer_identity(self):
        self.client.force_authenticate(self.buyer)
        created = self.client.post("/api/orders/", {
            "produce": self.produce.id, "quantity_kg": "2",
            "dest_latitude": -1.28, "dest_longitude": 36.82,
        }, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["seller_name"], self.farmer.display_name)

        self.client.force_authenticate(self.farmer)
        incoming = self.client.get("/api/orders/")

        self.assertEqual(incoming.status_code, 200)
        self.assertEqual(incoming.data[0]["id"], created.data["id"])
        self.assertEqual(incoming.data[0]["buyer_name"], self.buyer.display_name)

    def test_buyer_sees_handover_code_only_after_payment_and_seller_confirmation(self):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=2, total_price=120,
            dest_latitude=-1.28, dest_longitude=36.82, delivery_code="1234",
        )
        self.client.force_authenticate(self.buyer)

        unpaid = self.client.get("/api/orders/")
        self.assertNotIn("delivery_code", unpaid.data[0])

        Payment.objects.create(
            order=order, phone_number="254712345678", amount=120, status=Payment.Status.PAID,
        )
        paid_but_unconfirmed = self.client.get("/api/orders/")
        self.assertNotIn("delivery_code", paid_but_unconfirmed.data[0])

        order.status = Order.Status.CONFIRMED
        order.save(update_fields=["status"])
        confirmed = self.client.get("/api/orders/")
        self.assertEqual(confirmed.data[0]["delivery_code"], "1234")

    @patch("marketplace.views.initiate_stk_push")
    def test_buyer_can_start_an_stk_payment_with_normalized_phone(self, initiate_stk_push):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=2, total_price=120,
            delivery_fee=300,
            dest_latitude=-1.28, dest_longitude=36.82, delivery_code="1234",
        )
        initiate_stk_push.return_value = {
            "CheckoutRequestID": "ws_CO_test_123",
            "MerchantRequestID": "merchant_test_123",
            "CustomerMessage": "Prompt sent",
        }
        self.client.force_authenticate(self.buyer)

        response = self.client.post(
            f"/api/orders/{order.id}/pay/", {"phone_number": "0712 345 678"}, format="json",
        )

        self.assertEqual(response.status_code, 202)
        payment = Payment.objects.get(order=order)
        self.assertEqual(payment.phone_number, "254712345678")
        self.assertEqual(payment.amount, 420)
        self.assertEqual(payment.checkout_request_id, "ws_CO_test_123")
        orders = self.client.get("/api/orders/")
        self.assertEqual(orders.data[0]["payment_status"], Payment.Status.INITIATED)
        initiate_stk_push.assert_called_once_with(payment, "254712345678")

    @patch("marketplace.views.initiate_stk_push")
    def test_stk_payment_rounds_legacy_order_total_and_rejects_invalid_phones(self, initiate_stk_push):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=1, total_price="12.50",
            dest_latitude=-1.28, dest_longitude=36.82, delivery_code="1234",
        )
        initiate_stk_push.return_value = {"CheckoutRequestID": "ws_CO_rounding"}
        self.client.force_authenticate(self.buyer)

        rounded_amount = self.client.post(
            f"/api/orders/{order.id}/pay/", {"phone_number": "0712345678"}, format="json",
        )
        self.assertEqual(rounded_amount.status_code, 202)
        order.refresh_from_db()
        self.assertEqual(order.total_price, 13)
        self.assertEqual(Payment.objects.get(order=order).amount, 13)

        invalid_phone = self.client.post(
            f"/api/orders/{order.id}/pay/", {"phone_number": "0201234567"}, format="json",
        )
        self.assertEqual(invalid_phone.status_code, 400)
        self.assertEqual(Payment.objects.filter(order=order).count(), 1)

    def test_mpesa_callback_marks_only_matching_successful_payment_paid(self):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=2, total_price=120,
            dest_latitude=-1.28, dest_longitude=36.82, delivery_code="1234",
        )
        payment = Payment.objects.create(
            order=order, phone_number="254712345678", amount=120,
            checkout_request_id="ws_CO_callback_123",
        )
        callback = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": payment.checkout_request_id,
                    "ResultCode": 0,
                    "CallbackMetadata": {"Item": [
                        {"Name": "Amount", "Value": 120},
                        {"Name": "MpesaReceiptNumber", "Value": "QAB123XYZ"},
                        {"Name": "PhoneNumber", "Value": 254712345678},
                    ]},
                },
            },
        }

        response = self.client.post("/api/payments/callback/", callback, format="json")

        self.assertEqual(response.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertEqual(payment.mpesa_receipt_number, "QAB123XYZ")
        self.assertEqual(
            self.client.post("/api/payments/callback/", callback, format="json").status_code,
            200,
        )
        self.assertEqual(Payment.objects.filter(order=order, status=Payment.Status.PAID).count(), 1)

    def test_mpesa_callback_does_not_mark_mismatched_amount_paid(self):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=2, total_price=120,
            dest_latitude=-1.28, dest_longitude=36.82, delivery_code="1234",
        )
        payment = Payment.objects.create(
            order=order, phone_number="254712345678", amount=120,
            checkout_request_id="ws_CO_mismatch_123",
        )
        response = self.client.post("/api/payments/callback/", {
            "Body": {"stkCallback": {
                "CheckoutRequestID": payment.checkout_request_id,
                "ResultCode": 0,
                "CallbackMetadata": {"Item": [
                    {"Name": "Amount", "Value": 1},
                    {"Name": "MpesaReceiptNumber", "Value": "QAB123XYZ"},
                    {"Name": "PhoneNumber", "Value": 254712345678},
                ]},
            }},
        }, format="json")

        self.assertEqual(response.status_code, 400)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.INITIATED)

    def test_manufacturer_can_sell_by_pair_and_confirm_delivery(self):
        manufacturer = User.objects.create_user(
            "maker1", password="Pass12345", role="manufacturer",
            latitude=-1.17, longitude=36.83, is_verified=True,
        )
        self.client.force_authenticate(manufacturer)
        listing = self.client.post("/api/produce/", {
            "name": "Leather shoes",
            "category": "footwear",
            "description": "Handmade leather shoes",
            "unit": "pair",
            "quantity": "12",
            "unit_price": "2500",
            "weight_per_unit_kg": "1.5",
            "latitude": manufacturer.latitude,
            "longitude": manufacturer.longitude,
        }, format="json")
        self.assertEqual(listing.status_code, 201)
        self.assertEqual(listing.data["quantity"], "12.00")
        self.assertEqual(listing.data["unit"], "pair")
        self.assertEqual(listing.data["supplier_type"], "Manufacturer / artisan")

        self.client.force_authenticate(self.buyer)
        thread = self.client.post("/api/chat-threads/", {
            "counterpart_id": manufacturer.id, "produce_id": listing.data["id"],
        }, format="json")
        self.assertEqual(thread.status_code, 201)
        self.client.force_authenticate(manufacturer)
        sent = self.client.post(
            f"/api/chat-threads/{thread.data['id']}/messages/",
            {"body": "I can confirm the shoe sizes before dispatch."},
            format="json",
        )
        self.assertEqual(sent.status_code, 201)

        self.client.force_authenticate(self.buyer)
        order = self.client.post("/api/orders/", {
            "produce": listing.data["id"], "quantity": "2",
            "preferred_vehicle": self.vehicle.id,
            "dest_latitude": self.buyer.latitude, "dest_longitude": self.buyer.longitude,
        }, format="json")
        self.assertEqual(order.status_code, 201)
        self.assertEqual(order.data["unit"], "pair")
        self.assertEqual(order.data["total_price"], "5000.00")
        Payment.objects.create(
            order=Order.objects.get(pk=order.data["id"]),
            phone_number="254712345678",
            amount=int(Decimal(order.data["total_due"])),
            status=Payment.Status.PAID,
        )

        self.client.force_authenticate(manufacturer)
        confirmed = self.client.post(f"/api/orders/{order.data['id']}/confirm/")
        self.assertEqual(confirmed.status_code, 200)
        job = DeliveryJob.objects.get(pk=confirmed.data["job_id"])
        self.assertEqual(job.weight_kg, 3)

    def test_transport_recommendations_match_product_care_and_shipping_weight(self):
        maker = User.objects.create_user("maker2", password="Pass12345", role="manufacturer")
        product = Produce.objects.create(
            farmer=maker, name="Kitenge fabric", category="textiles", unit="meter",
            quantity_kg=100, price_per_kg=350, weight_per_unit_kg="0.5",
            latitude=-1.17, longitude=36.83,
        )
        protected_vehicle = Vehicle.objects.create(
            owner=self.trans, kind="pickup", plate="KTEST2", capacity_kg=3,
            rate_per_km=45, services=["dry_storage", "secure_packaging", "careful_handling"],
        )
        self.client.force_authenticate(self.buyer)
        matches = self.client.get("/api/vehicles/recommendations/", {
            "produce": product.id, "quantity_kg": 6,
        })
        self.assertEqual(matches.status_code, 200)
        match = next(item for item in matches.data if item["id"] == protected_vehicle.id)
        self.assertEqual(match["required_services"], ["dry_storage", "secure_packaging", "careful_handling"])
        self.assertEqual(match["match_percent"], 100)

        too_heavy = self.client.get("/api/vehicles/recommendations/", {
            "produce": product.id, "quantity_kg": 7,
        })
        self.assertNotIn(protected_vehicle.id, [item["id"] for item in too_heavy.data])

    def test_sample_request_selects_transport_and_can_be_tracked(self):
        self.client.force_authenticate(self.buyer)
        matches = self.client.get(
            "/api/vehicles/recommendations/",
            {"produce": self.produce.id, "quantity_kg": 1},
        )
        self.assertEqual(matches.status_code, 200)
        self.assertEqual(matches.data[0]["id"], self.vehicle.id)
        self.assertGreater(matches.data[0]["match_percent"], 0)

        response = self.client.post("/api/sample-requests/", {
            "produce": self.produce.id, "quantity_kg": "1",
            "preferred_vehicle": self.vehicle.id,
            "dest_latitude": -1.28, "dest_longitude": 36.82,
            "delivery_address": "Nairobi"}, format="json")
        self.assertEqual(response.status_code, 201)
        sample_id = response.data["id"]

        self.client.force_authenticate(self.farmer)
        accepted = self.client.post(f"/api/sample-requests/{sample_id}/accept/")
        self.assertEqual(accepted.status_code, 200)
        job_id = accepted.data["job_id"]

        self.client.force_authenticate(self.trans)
        wrong_vehicle = self.client.post(
            f"/api/jobs/{job_id}/accept/", {"vehicle_id": self.vehicle.id}, format="json")
        self.assertEqual(wrong_vehicle.status_code, 200)
        self.client.force_authenticate(self.buyer)
        tracking = self.client.get(f"/api/jobs/{job_id}/")
        self.assertEqual(tracking.status_code, 200)
        self.assertEqual(tracking.data["sample_request"], sample_id)
        self.assertEqual(tracking.data["supplier_name"], "f1")
        self.assertTrue(tracking.data["events"])

    def test_buyer_can_message_supplier_and_see_verification(self):
        self.client.force_authenticate(self.buyer)
        listing = self.client.get("/api/produce/").data[0]
        self.assertIn("farmer_verified", listing)
        self.assertTrue(listing["farmer_verified"])
        response = self.client.post("/api/messages/", {
            "produce": self.produce.id, "body": "Can you share harvest details?",
        }, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["sender_name"], "b1")

        self.client.force_authenticate(self.farmer)
        conversation = self.client.get("/api/messages/", {"produce": self.produce.id})
        self.assertEqual(conversation.status_code, 200)
        self.assertEqual(len(conversation.data), 1)

    def test_dedicated_chat_thread_supports_two_way_messages(self):
        self.client.force_authenticate(self.buyer)
        thread = self.client.post("/api/chat-threads/", {
            "counterpart_id": self.farmer.id, "produce_id": self.produce.id,
        }, format="json")
        self.assertEqual(thread.status_code, 201)
        thread_id = thread.data["id"]

        sent = self.client.post(f"/api/chat-threads/{thread_id}/messages/",
                                {"body": "Is this from today's harvest?"}, format="json")
        self.assertEqual(sent.status_code, 201)
        self.client.force_authenticate(self.farmer)
        response = self.client.post(f"/api/chat-threads/{thread_id}/messages/",
                                    {"body": "Yes, harvested this morning."}, format="json")
        self.assertEqual(response.status_code, 201)
        messages = self.client.get(f"/api/chat-threads/{thread_id}/messages/")
        self.assertEqual(len(messages.data), 2)

    def test_only_verified_transporters_can_browse_and_accept_paid_jobs(self):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=10, total_price=600,
            dest_latitude=-1.28, dest_longitude=36.82, delivery_code="1234",
        )
        job = DeliveryJob.objects.create(
            order=order, pickup_lat=self.produce.latitude, pickup_lon=self.produce.longitude,
            drop_lat=self.buyer.latitude, drop_lon=self.buyer.longitude,
            distance_km=10, weight_kg=10, fee=450,
        )
        unverified = User.objects.create_user(
            "unverified-transporter", password="Pass12345", role="transporter",
        )
        vehicle = Vehicle.objects.create(
            owner=unverified, kind="pickup", plate="KUNVER1", capacity_kg=1000, rate_per_km=45,
        )
        self.client.force_authenticate(unverified)

        self.assertEqual(self.client.get("/api/jobs/").data, [])
        response = self.client.post(
            f"/api/jobs/{job.id}/accept/", {"vehicle_id": vehicle.id}, format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_return_trip_matches_paid_open_cargo_near_last_dropoff(self):
        previous_order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=2, total_price=120,
            delivery_fee=300, dest_latitude=-1.28, dest_longitude=36.82, delivery_code="4321",
        )
        last_delivery = DeliveryJob.objects.create(
            order=previous_order, transporter=self.trans, vehicle=self.vehicle,
            pickup_lat=self.produce.latitude, pickup_lon=self.produce.longitude,
            drop_lat=-1.28, drop_lon=36.82, distance_km=10, weight_kg=2,
            fee=300, status=DeliveryJob.Status.DELIVERED, completed_at=timezone.now(),
        )
        Payment.objects.create(
            order=previous_order, phone_number="254712345678",
            amount=420, status=Payment.Status.PAID,
        )
        return_produce = Produce.objects.create(
            farmer=self.farmer, name="Return potatoes", quantity_kg=100,
            price_per_kg=30, latitude=-1.29, longitude=36.83,
        )
        return_order = Order.objects.create(
            buyer=self.buyer, produce=return_produce, quantity_kg=20, total_price=600,
            delivery_fee=300, dest_latitude=-1.35, dest_longitude=36.9, delivery_code="9876",
        )
        Payment.objects.create(
            order=return_order, phone_number="254712345678",
            amount=900, status=Payment.Status.PAID,
        )
        matching_job = DeliveryJob.objects.create(
            order=return_order, pickup_lat=return_produce.latitude, pickup_lon=return_produce.longitude,
            drop_lat=-1.35, drop_lon=36.9, distance_km=12, weight_kg=20, fee=450,
        )
        self.client.force_authenticate(self.trans)

        response = self.client.get("/api/jobs/return_matches/", {"vehicle": self.vehicle.id})

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.data], [matching_job.id])
        self.assertEqual(response.data[0]["return_match_radius_km"], 25)
        self.assertLessEqual(response.data[0]["pickup_distance_km"], 25)

    def test_settlement_callback_updates_each_payout_independently(self):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=2, total_price=120,
            delivery_fee=300, dest_latitude=-1.28, dest_longitude=36.82, delivery_code="4321",
        )
        settlement = Settlement.objects.create(order=order, farmer_amount=120, transporter_amount=300)
        farmer_transfer = SettlementTransfer.objects.create(
            settlement=settlement, beneficiary=SettlementTransfer.Beneficiary.FARMER,
            amount=120, phone_number="254712345678", status=SettlementTransfer.Status.INITIATED,
            conversation_id="b2c_conversation_123",
        )
        SettlementTransfer.objects.create(
            settlement=settlement, beneficiary=SettlementTransfer.Beneficiary.TRANSPORTER,
            amount=300, phone_number="254712345679",
        )
        response = self.client.post("/api/settlements/callback/", {
            "Result": {
                "ResultCode": 0,
                "ResultDesc": "The service request is processed successfully.",
                "ConversationID": farmer_transfer.conversation_id,
                "OriginatorConversationID": "originator_123",
                "TransactionID": "QAB123XYZ",
                "ResultParameters": {"ResultParameter": [
                    {"Key": "TransactionAmount", "Value": 120},
                ]},
            },
        }, format="json")

        self.assertEqual(response.status_code, 200)
        farmer_transfer.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual(farmer_transfer.status, SettlementTransfer.Status.PAID)
        self.assertEqual(settlement.status, Settlement.Status.PARTIAL)

    def test_seller_can_start_a_direct_chat_with_a_buyer(self):
        self.client.force_authenticate(self.farmer)
        thread = self.client.post(
            "/api/chat-threads/",
            {"counterpart_id": self.buyer.id},
            format="json",
        )

        self.assertEqual(thread.status_code, 201)
        self.assertIsNone(thread.data["produce"])

        response = self.client.post(
            f"/api/chat-threads/{thread.data['id']}/messages/",
            {"body": "Are you currently sourcing tomatoes?"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_transporter_can_open_a_carrier_chat(self):
        self.client.force_authenticate(self.buyer)
        response = self.client.post("/api/chat-threads/", {
            "counterpart_id": self.trans.id, "vehicle_id": self.vehicle.id,
        }, format="json")
        self.assertEqual(response.status_code, 201)
        thread_id = response.data["id"]

        self.client.force_authenticate(self.trans)
        response = self.client.post(
            f"/api/chat-threads/{thread_id}/messages/",
            {"body": "I can provide refrigerated delivery."}, format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["produce"])

    def test_supplier_can_upload_product_photos_by_view_and_color(self):
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), color="#557733").save(buffer, format="PNG")
        image = SimpleUploadedFile("produce.png", buffer.getvalue(), content_type="image/png")
        self.client.force_authenticate(self.farmer)
        response = self.client.post(
            f"/api/produce/{self.produce.id}/images/?mine=1",
            {"photo": image, "angle": "side", "color_label": "Green", "color_hex": "#557733"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 201)
        listing = self.client.get(f"/api/produce/{self.produce.id}/?mine=1")
        self.assertEqual(listing.data["images"][0]["angle"], "side")
        self.assertEqual(listing.data["images"][0]["color_label"], "Green")
        uploaded = ProductImage.objects.get(pk=response.data["id"])
        uploaded.photo.delete(save=False)
        uploaded.delete()

    def test_completed_order_and_delivery_can_be_reviewed(self):
        order = Order.objects.create(
            buyer=self.buyer, produce=self.produce, quantity_kg=10,
            total_price=600, status=Order.Status.DELIVERED,
            dest_latitude=self.buyer.latitude, dest_longitude=self.buyer.longitude,
            delivery_code="1234",
        )
        job = DeliveryJob.objects.create(
            order=order, transporter=self.trans, vehicle=self.vehicle,
            pickup_lat=self.produce.latitude, pickup_lon=self.produce.longitude,
            drop_lat=self.buyer.latitude, drop_lon=self.buyer.longitude,
            distance_km=10, weight_kg=10, fee=450,
            status=DeliveryJob.Status.DELIVERED,
        )

        self.client.force_authenticate(self.buyer)
        supplier_review = self.client.post("/api/reviews/", {
            "order": order.id, "rating": 5, "comment": "Fresh produce and quick handover.",
        }, format="json")
        self.assertEqual(supplier_review.status_code, 201)
        carrier_review = self.client.post("/api/reviews/", {
            "job": job.id, "rating": 4, "comment": "Handled the delivery carefully.",
        }, format="json")
        self.assertEqual(carrier_review.status_code, 201)
        self.assertEqual(carrier_review.data["reviewee"], self.trans.id)


class AdvisorEndpointTests(APITestCase):
    def setUp(self):
        self.farmer = User.objects.create_user(
            "advisor_farmer", password="Pass12345", role="farmer", county="Nakuru",
        )
        self.other_farmer = User.objects.create_user(
            "other_farmer", password="Pass12345", role="farmer",
            phone="+254700123456", email="private@example.com",
        )
        self.buyer = User.objects.create_user("advisor_buyer", password="Pass12345", role="buyer")
        self.tomatoes = Produce.objects.create(
            farmer=self.farmer, name="Tomatoes", quantity_kg=100,
            price_per_kg=60, latitude=-1.17, longitude=36.83,
        )
        Produce.objects.create(
            farmer=self.other_farmer, name="Tomatoes", quantity_kg=50,
            price_per_kg=80, latitude=-1.17, longitude=36.83,
        )

    def test_advisor_requires_authentication(self):
        response = self.client.post(
            "/api/advisor/", {"question": "What are tomato prices?"}, format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_price_answer_uses_active_platform_listing_average_and_caveat(self):
        self.client.force_authenticate(self.buyer)
        response = self.client.post(
            "/api/advisor/",
            {"question": "What are tomato prices?", "language": "en"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("KES 70.00/kg", response.data["answer"])
        self.assertIn("not guaranteed market prices", response.data["answer"])
        self.assertEqual(response.data["sources"], ["Active ShambaRoute listings"])

    def test_price_answer_does_not_substitute_unrelated_products(self):
        self.client.force_authenticate(self.buyer)
        response = self.client.post(
            "/api/advisor/",
            {"question": "What is the maize price?", "language": "en"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("couldn't find an active listing for that product", response.data["answer"])
        self.assertNotIn("Tomatoes: KES", response.data["answer"])

    def test_swahili_question_matches_english_product_listing(self):
        self.client.force_authenticate(self.buyer)
        response = self.client.post(
            "/api/advisor/",
            {"question": "Bei ya nyanya ni kiasi gani?", "language": "sw"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Tomatoes: KES 70.00/kg", response.data["answer"])
        self.assertIn("si bei ya soko", response.data["answer"])
        self.assertEqual(response.data["sources"], ["Matangazo yanayotumika ya ShambaRoute"])

    def test_stock_answer_omits_supplier_contact_details(self):
        self.client.force_authenticate(self.buyer)
        response = self.client.post(
            "/api/advisor/",
            {"question": "Which sellers have tomatoes in stock?", "language": "sw"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Tomatoes", response.data["answer"])
        self.assertIn("Nakuru", response.data["answer"])
        self.assertNotIn("+254700123456", response.data["answer"])
        self.assertNotIn("private@example.com", response.data["answer"])

    def test_order_answer_only_uses_the_buyers_orders_and_never_exposes_delivery_code(self):
        own_order = Order.objects.create(
            buyer=self.buyer, produce=self.tomatoes, quantity_kg=2,
            total_price=120, dest_latitude=-1.28, dest_longitude=36.82,
            delivery_code="6381",
        )
        other_buyer = User.objects.create_user("other_buyer", password="Pass12345", role="buyer")
        Order.objects.create(
            buyer=other_buyer, produce=self.tomatoes, quantity_kg=3,
            total_price=180, dest_latitude=-1.28, dest_longitude=36.82,
            delivery_code="9876",
        )

        self.client.force_authenticate(self.buyer)
        response = self.client.post(
            "/api/advisor/",
            {"question": "What is the status of my order?", "language": "en"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(f"{own_order.produce.name} · 2.00 kg · pending", response.data["answer"])
        self.assertNotIn("6381", response.data["answer"])
        self.assertNotIn("9876", response.data["answer"])
