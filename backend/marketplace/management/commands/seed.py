import csv
import random
import re
from decimal import Decimal
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from logistics.models import Vehicle
from marketplace.models import Produce


COUNTIES = {
    "Kiambu": (-1.1714, 36.8356),
    "Nakuru": (-0.3031, 36.0800),
    "Nairobi": (-1.2864, 36.8172),
    "Muranga": (-0.7210, 37.1526),
    "Nyeri": (-0.4201, 36.9511),
    "Baringo": (0.4917, 35.7430),
    "Machakos": (-1.5177, 37.2634),
    "Kilifi": (-3.5107, 39.9093),
    "Homa Bay": (-0.5273, 34.4571),
    "Mombasa": (-4.0435, 39.6682),
    "Narok": (-1.0783, 35.8601),
    "Uasin Gishu": (0.5143, 35.2698),
    "Kisumu": (-0.0917, 34.7680),
}
PRODUCE = {
    "Tomatoes": (60, 3),
    "Onions": (80, 14),
    "Cabbages": (30, 7),
    "Potatoes": (50, 30),
    "Kale": (35, 2),
    "Maize": (55, 30),
}
MAKER_PRODUCTS = [
    ("Kitenge fabric", "textiles", "meter", 350, 0.35, "Printed cotton fabric sold by the meter.", "kitenge.jpg", 1),
    ("Woven basket (kiondo)", "crafts", "piece", 1800, 0.5, "Handwoven basket made by a local artisan.", "kiondo.jpg", 2),
    ("Wooden furniture", "furniture", "piece", 12500, 18, "Locally made wooden furniture; message the maker for details.", "wooden-furniture.jpg", 4),
    ("Charcoal briquettes", "fuel", "sack", 1200, 20, "Locally made charcoal briquettes, packed in sacks.", "charcoal-briquettes.jpg", 5),
    ("Honey", "processed_food", "jar", 650, 0.7, "Locally produced honey in a sealed jar.", "honey.jpg", 6),
    ("Peanut butter", "processed_food", "jar", 500, 0.5, "Locally made peanut butter in a sealed jar.", "peanut-butter.jpg", 7),
]
PRODUCE_PHOTOS = {
    "Tomatoes": "tomatoes.jpg",
    "Onions": "onions.jpg",
    "Cabbages": "vegetable-market.jpg",
    "Potatoes": "potatoes.jpg",
    "Kale": "cabbages.jpg",
    "Maize": "corn.jpg",
}
CSV_SELLER_LISTINGS = {
    "SEL-001": {
        "name": "Potatoes", "category": "fresh_produce", "unit": "kg",
        "quantity": "1500", "price": "50", "weight": "1", "shelf_life": 30,
        "photo": "potatoes.jpg", "description": "Simulated demo listing of locally grown potatoes.",
    },
    "SEL-002": {
        "name": "Honey", "category": "processed_food", "unit": "jar",
        "quantity": "300", "price": "650", "weight": "0.7", "shelf_life": 180,
        "photo": "honey.jpg", "description": "Simulated demo listing of locally produced honey.",
    },
    "SEL-003": {
        "name": "Woven basket (kiondo)", "category": "crafts", "unit": "piece",
        "quantity": "120", "price": "1800", "weight": "0.5", "shelf_life": 365,
        "photo": "kiondo.jpg", "description": "Simulated demo listing of a handwoven Kenyan basket.",
    },
    "SEL-004": {
        "name": "Kitenge fabric", "category": "textiles", "unit": "meter",
        "quantity": "400", "price": "350", "weight": "0.35", "shelf_life": 365,
        "photo": "kitenge.jpg", "description": "Simulated demo listing of printed cotton fabric.",
    },
    "SEL-005": {
        "name": "Peanut butter", "category": "processed_food", "unit": "jar",
        "quantity": "300", "price": "500", "weight": "0.5", "shelf_life": 180,
        "photo": "peanut-butter.jpg", "description": "Simulated demo listing of locally made peanut butter.",
    },
    "SEL-006": {
        "name": "Tomatoes", "category": "fresh_produce", "unit": "kg",
        "quantity": "1500", "price": "60", "weight": "1", "shelf_life": 3,
        "photo": "tomatoes.jpg", "description": "Simulated demo listing of fresh tomatoes.",
    },
}
OBSOLETE_DEMO_PRODUCTS = {
    "Vegetable market",
    "Vegetable market box",
    "Vitenge fabric",
    "Woven market basket",
    "Kenyan honey",
    "Leather shoes",
    "Charcoal jiko",
    "Wooden stool",
    "Honey jar",
}


class Command(BaseCommand):
    help = "Create realistic simulated ShambaRoute demo data"

    def handle(self, *args, **options):
        n = 0

        def load_csv_demo_users():
            fixture = Path(__file__).resolve().parents[2] / "fixtures" / "agrilink_demo_users.csv"
            with fixture.open(encoding="utf-8-sig", newline="") as demo_file:
                for row in csv.DictReader(demo_file):
                    source_role = row["role"].strip().lower()
                    entity_type = row["entity_type"].strip()
                    if source_role == "seller":
                        role = "farmer" if "farm" in entity_type.lower() else "manufacturer"
                    elif source_role in {"buyer", "transporter"}:
                        role = source_role
                    else:
                        raise CommandError(f"Unsupported role {row['role']!r} in demo users CSV.")

                    county = row["county"].strip()
                    if county not in COUNTIES:
                        raise CommandError(f"Add coordinates for {county!r} before seeding demo users.")
                    latitude, longitude = COUNTIES[county]
                    full_name = row["full_name"].strip().split()
                    defaults = {
                        "role": role,
                        "first_name": full_name[0] if full_name else "",
                        "last_name": " ".join(full_name[1:]),
                        "email": row["email"].strip(),
                        "phone": row["phone"].strip(),
                        "county": county,
                        "town": row["town"].strip(),
                        "latitude": latitude,
                        "longitude": longitude,
                        "landmark": row["town"].strip(),
                        "business_name": row["demo_business_name"].strip(),
                        "entity_type": entity_type,
                        "products_or_needs": row["products_or_needs"].strip(),
                        "capacity_or_volume": row["capacity_or_volume"].strip(),
                        "vehicle_or_use_case": row["vehicle_or_use_case"].strip(),
                        "is_verified": row["verified"].strip().lower() == "true",
                        "directory_rating": Decimal(row["rating"]) if row["rating"].strip() else None,
                        "is_directory_visible": role == "buyer",
                    }
                    user, created = User.objects.get_or_create(username=row["user_id"].strip(), defaults=defaults)
                    for field, value in defaults.items():
                        setattr(user, field, value)
                    if created:
                        user.set_password("Pass1234!")
                    user.save()

                    if role == "transporter":
                        vehicle_description = defaults["vehicle_or_use_case"]
                        plate_match = re.search(r"\(([^)]+)\)", vehicle_description)
                        capacity_match = re.search(r"(\d+)\s*kg", defaults["capacity_or_volume"], re.IGNORECASE)
                        rate_match = re.search(r"KES\s*(\d+(?:\.\d+)?)\s*/km", vehicle_description, re.IGNORECASE)
                        if not (plate_match and capacity_match and rate_match):
                            raise CommandError(f"Could not read vehicle details for {row['user_id']}.")
                        vehicle_type = vehicle_description.lower()
                        if "van" in vehicle_type:
                            kind = "canter"
                        elif "lorry" in vehicle_type or "commercial truck" in vehicle_type:
                            kind = "lorry"
                        elif "pickup" in vehicle_type or "station wagon" in vehicle_type or "probox" in vehicle_type:
                            kind = "pickup"
                        else:
                            raise CommandError(f"Unsupported vehicle type for {row['user_id']}.")
                        services = (
                            ["cold_chain", "insulated", "careful_handling", "secure_packaging"]
                            if "refrigerated" in vehicle_type
                            else ["ventilated", "crates", "careful_handling", "secure_packaging"]
                        )
                        if kind == "lorry":
                            services.append("dry_storage")
                        Vehicle.objects.update_or_create(
                            plate=re.sub(r"\s+", "", plate_match.group(1)),
                            defaults={
                                "owner": user,
                                "kind": kind,
                                "capacity_kg": int(capacity_match.group(1)),
                                "rate_per_km": Decimal(rate_match.group(1)),
                                "services": services,
                                "service_notes": defaults["products_or_needs"],
                            },
                        )

        def make_user(role, prefix, county, jitter=0.15, stable_number=None):
            nonlocal n
            if stable_number is None:
                n += 1
                account_number = n
                phone = f"07{n:08d}"
            else:
                account_number = stable_number
                phone = f"0799{stable_number:06d}"
            lat, lon = COUNTIES[county]
            user, created = User.objects.get_or_create(
                username=f"{prefix}{account_number}",
                defaults={
                    "role": role, "phone": phone, "county": county,
                    "latitude": lat + random.uniform(-jitter, jitter),
                    "longitude": lon + random.uniform(-jitter, jitter),
                    "landmark": f"Near {county} market, simulated",
                    "is_verified": True,
                },
            )
            if created:
                user.set_password("Pass1234!")
                user.save(update_fields=["password"])
            return user

        load_csv_demo_users()

        for username, listing in CSV_SELLER_LISTINGS.items():
            seller = User.objects.filter(
                username=username, role__in=("farmer", "manufacturer")
            ).first()
            if seller is None:
                raise CommandError(f"CSV demo seller {username} was not created.")
            Produce.objects.get_or_create(
                farmer=seller,
                name=listing["name"],
                defaults={
                    "category": listing["category"],
                    "description": listing["description"],
                    "unit": listing["unit"],
                    "quantity_kg": Decimal(listing["quantity"]),
                    "price_per_kg": Decimal(listing["price"]),
                    "weight_per_unit_kg": Decimal(listing["weight"]),
                    "shelf_life_days": listing["shelf_life"],
                    "photo_url": f"/product-images/{listing['photo']}",
                    "latitude": seller.latitude,
                    "longitude": seller.longitude,
                    "landmark": seller.landmark,
                },
            )

        demo_farmers = []
        for _ in range(20):
            county = random.choice(["Kiambu", "Nakuru", "Muranga", "Nyeri"])
            demo_farmers.append(make_user("farmer", "farmer", county))

        for index, (name, (price, shelf)) in enumerate(PRODUCE.items()):
            farmer = demo_farmers[index]
            unit = "kg"
            photo = PRODUCE_PHOTOS.get(name, "")
            Produce.objects.get_or_create(
                farmer=farmer,
                name=name,
                defaults={
                    "category": "fresh_produce",
                    "unit": unit,
                    "quantity_kg": Decimal(random.randint(100, 3000)),
                    "price_per_kg": (Decimal(price) * Decimal(str(random.uniform(0.85, 1.2)))).quantize(Decimal("0.01")),
                    "weight_per_unit_kg": Decimal("12") if unit == "crate" else Decimal("1"),
                    "shelf_life_days": shelf,
                    "photo_url": f"/product-images/{photo}" if photo else "",
                    "latitude": farmer.latitude,
                    "longitude": farmer.longitude,
                    "landmark": farmer.landmark,
                },
            )

        for name, category, unit, price, weight, description, photo, maker_number in MAKER_PRODUCTS:
            county = random.choice(["Nairobi", "Kiambu", "Nakuru", "Muranga"])
            maker = make_user("manufacturer", "maker", county, stable_number=maker_number)
            Produce.objects.get_or_create(
                farmer=maker,
                name=name,
                defaults={
                    "category": category,
                    "description": description,
                    "brand_name": f"Demo Kenyan Maker {maker_number}",
                    "unit": unit,
                    "quantity_kg": Decimal(random.randint(30, 250)),
                    "price_per_kg": Decimal(price),
                    "weight_per_unit_kg": Decimal(str(weight)),
                    "shelf_life_days": 90 if category == "processed_food" else 3,
                    "photo_url": f"/product-images/{photo}" if photo else "",
                    "latitude": maker.latitude,
                    "longitude": maker.longitude,
                    "landmark": maker.landmark,
                },
            )

        demo_sellers = list(User.objects.filter(role="farmer", username__startswith="farmer"))
        demo_sellers += list(User.objects.filter(role="manufacturer", username__startswith="maker"))
        demo_products = Produce.objects.filter(farmer__in=demo_sellers)
        desired_names = list(PRODUCE) + [product[0] for product in MAKER_PRODUCTS]

        for product in demo_products:
            photo = PRODUCE_PHOTOS.get(product.name)
            if photo and (not product.photo_url or product.photo_url.startswith("/product-images/")):
                product.photo_url = f"/product-images/{photo}"
                product.save(update_fields=["photo_url"])

        def retire(product):
            has_history = (
                product.orders.exists()
                or product.sample_requests.exists()
                or product.chat_threads.exists()
                or product.messages.exists()
                or product.images.exists()
            )
            if has_history:
                product.is_active = False
                product.save(update_fields=["is_active"])
            else:
                product.delete()

        for name in desired_names:
            listings = list(demo_products.filter(name=name).order_by("-is_active", "id"))
            for duplicate in listings[1:]:
                retire(duplicate)
            if listings and not listings[0].is_active:
                listings[0].is_active = True
                listings[0].save(update_fields=["is_active"])

        for obsolete in demo_products.filter(name__in=OBSOLETE_DEMO_PRODUCTS):
            retire(obsolete)

        for _ in range(6):
            make_user("buyer", "buyer", random.choice(["Nairobi", "Nakuru"]), jitter=0.05)

        plate_no = 0
        for _ in range(8):
            transporter = make_user("transporter", "transporter", random.choice(["Nairobi", "Kiambu", "Nakuru"]))
            kinds = [
                ("boda", 100, 25, ["crates", "careful_handling"]),
                ("pickup", 1000, 45, ["insulated", "ventilated", "crates", "careful_handling", "secure_packaging"]),
                ("canter", 4000, 70, ["cold_chain", "insulated", "crates", "careful_handling", "secure_packaging"]),
                ("lorry", 10000, 110, ["cold_chain", "insulated", "dry_storage", "crates", "careful_handling", "secure_packaging"]),
            ]
            for kind, capacity, rate, services in random.sample(kinds, k=random.randint(1, 2)):
                plate_no += 1
                Vehicle.objects.get_or_create(
                    plate=f"KSIM{plate_no:03d}",
                    defaults={
                        "owner": transporter, "kind": kind, "capacity_kg": capacity,
                        "rate_per_km": rate, "services": services,
                        "service_notes": "Simulated demo capability; confirm conditions with carrier.",
                    },
                )

        service_by_kind = {
            "boda": ["crates", "careful_handling"],
            "pickup": ["insulated", "ventilated", "crates", "careful_handling", "secure_packaging"],
            "canter": ["cold_chain", "insulated", "crates", "careful_handling", "secure_packaging"],
            "lorry": ["cold_chain", "insulated", "dry_storage", "crates", "careful_handling", "secure_packaging"],
        }
        demo_vehicles = Vehicle.objects.filter(plate__startswith="KSIM", owner__username__startswith="transporter")
        for vehicle in demo_vehicles:
            vehicle.services = service_by_kind[vehicle.kind]
            vehicle.service_notes = "Simulated demo capability; confirm conditions with carrier."
        Vehicle.objects.bulk_update(demo_vehicles, ["services", "service_notes"])

        self.stdout.write(self.style.SUCCESS("Seed data created. Password for all: Pass1234!"))
