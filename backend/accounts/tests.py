from rest_framework.test import APITestCase
from .models import User


class BuyerDirectoryTests(APITestCase):
    def setUp(self):
        self.seller = User.objects.create_user(
            "seller1", password="Pass12345", role=User.Role.FARMER,
        )
        self.visible_buyer = User.objects.create_user(
            "buyer1",
            password="Pass12345",
            role=User.Role.BUYER,
            first_name="Amina",
            business_name="Nyali Fresh",
            email="amina@example.com",
            phone="+254733000000",
            county="Mombasa",
            products_or_needs="Kitenge fabric",
            is_directory_visible=True,
        )
        self.hidden_buyer = User.objects.create_user(
            "buyer2", password="Pass12345", role=User.Role.BUYER,
            email="hidden@example.com",
        )

    def test_sellers_can_find_only_buyers_who_opted_in(self):
        self.client.force_authenticate(self.seller)
        response = self.client.get("/api/buyers/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["business_name"], "Nyali Fresh")
        self.assertEqual(response.data[0]["email"], "amina@example.com")
        self.assertEqual(response.data[0]["products_or_needs"], "Kitenge fabric")

    def test_buyers_can_opt_into_the_directory(self):
        self.client.force_authenticate(self.hidden_buyer)
        response = self.client.patch("/api/auth/me/", {"is_directory_visible": True}, format="json")

        self.assertEqual(response.status_code, 200)
        self.hidden_buyer.refresh_from_db()
        self.assertTrue(self.hidden_buyer.is_directory_visible)

    def test_buyers_cannot_browse_the_buyer_directory(self):
        self.client.force_authenticate(self.hidden_buyer)
        response = self.client.get("/api/buyers/")

        self.assertEqual(response.status_code, 403)
