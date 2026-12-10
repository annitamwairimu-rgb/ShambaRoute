import re

from django.db.models import Avg, Count, Q, Sum
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from logistics.models import DeliveryJob
from .models import Order, Produce, SampleRequest

GENERIC_QUESTION_WORDS = {
    "a", "all", "are", "available", "average", "averages", "board", "can", "current",
    "do", "find", "for", "have", "how", "in", "is", "listing", "listings", "market",
    "me", "much", "my", "need", "needs", "of", "order", "prices", "price", "quantity",
    "see", "seller", "sellers", "show", "stock", "the", "there", "what", "which", "with",
    "za", "bei", "soko", "orodha", "matangazo", "bidhaa", "zilizopo", "tafadhali",
    "ya", "ni", "na", "nionyeshe", "i", "should", "size", "gani", "cha", "kuagiza",
    "kiasi", "mahitaji",
}
SWAHILI_PRODUCT_ALIASES = {
    "nyanya": "tomato",
    "viazi": "potato",
    "vitunguu": "onion",
    "kitunguu": "onion",
    "kabichi": "cabbage",
    "mahindi": "corn",
    "asali": "honey",
    "maharagwe": "bean",
    "mchele": "rice",
}
SWAHILI_STATUSES = {
    "pending": "inasubiri",
    "confirmed": "imethibitishwa",
    "delivered": "imewasilishwa",
    "cancelled": "imeghairiwa",
    "requested": "imeombwa",
    "accepted": "imekubaliwa",
    "declined": "imekataliwa",
    "in_transit": "iko njiani",
}


class AdvisorQuestionSerializer(serializers.Serializer):
    question = serializers.CharField(min_length=2, max_length=500, trim_whitespace=True)
    language = serializers.ChoiceField(choices=("en", "sw"), default="en")


def _text(language, english, swahili):
    return swahili if language == "sw" else english


def _listings_for_user(user):
    if user.role in ("farmer", "manufacturer"):
        return Produce.objects.filter(farmer=user, is_active=True, quantity_kg__gt=0)
    return Produce.objects.filter(is_active=True, quantity_kg__gt=0)


def _named_rows(question, rows):
    normalized = question.casefold()
    return [
        row for row in rows
        if _question_mentions(normalized, row["name"])
    ]


def _question_mentions(question, name):
    normalized_name = name.casefold()
    if normalized_name in question:
        return True

    def singular(word):
        if word.endswith("ies"):
            return word[:-3] + "y"
        if word.endswith("oes"):
            return word[:-2]
        if word.endswith("s") and len(word) > 3:
            return word[:-1]
        return word

    question_words = {singular(word) for word in re.findall(r"[a-z]+", question.casefold())}
    question_words.update(
        SWAHILI_PRODUCT_ALIASES[word]
        for word in tuple(question_words)
        if word in SWAHILI_PRODUCT_ALIASES
    )
    name_words = {singular(word) for word in re.findall(r"[a-z]+", normalized_name)}
    return bool(question_words & name_words)


def _is_generic_question(question):
    words = set(re.findall(r"[a-z]+", question.casefold()))
    return not (words - GENERIC_QUESTION_WORDS)


def _is_order_quantity_question(question):
    normalized = question.casefold()
    return any(term in normalized for term in (
        "how much should i order", "how many should i order", "how much do i need",
        "how many do i need", "quantity to order", "order size", "my needs",
        "kiasi cha kuagiza", "kiasi gani cha kuagiza", "mahitaji ya kuagiza",
    ))


def _answer_prices(question, language):
    rows = list(
        Produce.objects.filter(is_active=True, quantity_kg__gt=0)
        .values("name", "unit")
        .annotate(
            average=Avg("price_per_kg"),
            listings=Count("id"),
            stock=Sum("quantity_kg"),
        )
        .order_by("name", "unit")
    )
    matching = _named_rows(question, rows)
    selected = matching or (rows[:5] if _is_generic_question(question) else [])
    if not selected:
        return (
            _text(
                language,
                "I couldn't find an active listing for that product, so I can't verify its current asking price.",
                "Sijaona tangazo linalotumika la bidhaa hiyo, kwa hivyo siwezi kuthibitisha bei yake ya sasa.",
            ),
            [_text(language, "ShambaRoute active listings", "Matangazo yanayotumika ya ShambaRoute")],
        )

    if language == "sw":
        details = [
            f'{row["name"]}: KES {row["average"]:.2f}/{row["unit"]} '
            f'({row["listings"]} {"tangazo" if row["listings"] == 1 else "matangazo"})'
            for row in selected
        ]
    else:
        details = [
            f'{row["name"]}: KES {row["average"]:.2f}/{row["unit"]} '
            f'({row["listings"]} listing{"s" if row["listings"] != 1 else ""})'
            for row in selected
        ]
    lead = _text(
        language,
        "These are average asking prices from active ShambaRoute listings, not guaranteed market prices or profits:",
        "Hizi ni wastani wa bei zilizoombwa kwenye matangazo yanayotumika ya ShambaRoute; si bei ya soko au faida iliyohakikishwa:",
    )
    caution = _text(
        language,
        "Prices are based only on current platform listings.",
        "Bei hizi zinatokana na matangazo ya sasa ya jukwaa pekee.",
    )
    return f"{lead}\n" + "\n".join(f"• {detail}" for detail in details) + f"\n{caution}", [
        _text(language, "Active ShambaRoute listings", "Matangazo yanayotumika ya ShambaRoute"),
    ]


def _answer_stock(user, question, language):
    products = _listings_for_user(user).select_related("farmer").order_by("name")
    matching = [product for product in products if _question_mentions(question.casefold(), product.name)]
    selected = matching or (list(products[:5]) if _is_generic_question(question) else [])
    if not selected:
        answer = _text(
            language,
            "I couldn't find active listings with available stock in the platform records.",
            "Sijaona matangazo yanayotumika yenye bidhaa zilizopo kwenye rekodi za jukwaa.",
        )
    else:
        if language == "sw":
            entries = [
                f"{product.name}: {product.quantity_kg} {product.unit} zinapatikana, "
                f"KES {product.price_per_kg:.2f}/{product.unit}; "
                f"muuzaji {product.farmer.display_name}"
                + (f", {product.farmer.county}" if product.farmer.county else "")
                + (", amethibitishwa" if product.farmer.is_verified else ", hajathibitishwa")
                for product in selected
            ]
        else:
            entries = [
                f"{product.name}: {product.quantity_kg} {product.unit} available, "
                f"KES {product.price_per_kg:.2f}/{product.unit}; "
                f"supplier {product.farmer.display_name}"
                + (f", {product.farmer.county}" if product.farmer.county else "")
                + (", verified" if product.farmer.is_verified else ", not verified")
                for product in selected
            ]
        answer = _text(
            language,
            "Here are active listings with stock:",
            "Haya hapa matangazo yanayotumika yenye bidhaa zilizopo:",
        ) + "\n" + "\n".join(f"• {entry}" for entry in entries)
    if user.role == "buyer" and _is_order_quantity_question(question):
        answer += "\n" + _text(
            language,
            "I can compare a stated quantity with listing stock, but the platform doesn't record your intended use, so I can't choose an order size for you.",
            "Ninaweza kulinganisha kiasi utakachotaja na bidhaa zilizopo, lakini jukwaa halirekodi matumizi unayokusudia, kwa hivyo siwezi kukuchagulia kiasi cha kuagiza.",
        )
    return answer, [_text(language, "Public active ShambaRoute listings", "Matangazo ya umma yanayotumika ya ShambaRoute")]


def _answer_orders(user, language):
    if user.role == "buyer":
        orders = Order.objects.filter(buyer=user).select_related("produce").order_by("-created_at")[:5]
        samples = SampleRequest.objects.filter(buyer=user).select_related("produce").order_by("-created_at")[:5]
    elif user.role in ("farmer", "manufacturer"):
        orders = Order.objects.filter(produce__farmer=user).select_related("produce").order_by("-created_at")[:5]
        samples = SampleRequest.objects.filter(produce__farmer=user).select_related("produce").order_by("-created_at")[:5]
    else:
        return None

    if language == "sw":
        entries = [
            f"Oda: {order.produce.name} · {order.quantity_kg} {order.produce.unit} · "
            f"{SWAHILI_STATUSES.get(order.status, order.status)}"
            for order in orders
        ]
        entries.extend(
            f"Sampuli: {sample.produce.name} · {sample.quantity_kg} {sample.produce.unit} · "
            f"{SWAHILI_STATUSES.get(sample.status, sample.status)}"
            for sample in samples
        )
    else:
        entries = [
            f"Order: {order.produce.name} · {order.quantity_kg} {order.produce.unit} · {order.status.replace('_', ' ')}"
            for order in orders
        ]
        entries.extend(
            f"Sample: {sample.produce.name} · {sample.quantity_kg} {sample.produce.unit} · {sample.status.replace('_', ' ')}"
            for sample in samples
        )
    if entries:
        answer = _text(language, "Your latest orders and samples:", "Hali ya oda na sampuli zako za hivi karibuni:")
        answer += "\n" + "\n".join(f"• {entry}" for entry in entries)
    else:
        answer = _text(language, "There are no orders or sample requests in your account yet.",
                       "Bado hakuna oda au maombi ya sampuli kwenye akaunti yako.")
    return answer, [_text(language, "Your ShambaRoute orders and sample requests", "Oda na maombi yako ya sampuli kwenye ShambaRoute")]


def _answer_transport(user, language):
    if user.role == "transporter":
        capacity = user.vehicles.filter(is_available=True).order_by("-capacity_kg").values_list(
            "capacity_kg", flat=True
        ).first()
        if capacity is None:
            answer = _text(
                language,
                "Add an available vehicle with its capacity to see matching open jobs.",
                "Ongeza gari lililo tayari pamoja na uwezo wake ili kuona kazi zinazolingana.",
            )
            return answer, [_text(language, "Your available ShambaRoute vehicles", "Magari yako yanayopatikana ya ShambaRoute")]
        jobs = DeliveryJob.objects.filter(status=DeliveryJob.Status.OPEN).filter(
            Q(vehicle__isnull=True) | Q(vehicle__owner=user),
            weight_kg__lte=capacity,
        ).select_related("order__produce", "sample_request__produce").order_by("created_at")[:5]
        if language == "sw":
            entries = [
                f"Kazi {job.id}: {job.produce.name} · {job.weight_kg:g} kg · "
                f"{job.distance_km:g} km · ada ya makadirio KES {job.fee}"
                for job in jobs
            ]
        else:
            entries = [
                f"Job {job.id}: {job.produce.name} · {job.weight_kg:g} kg · "
                f"{job.distance_km:g} km · estimated fee KES {job.fee}"
                for job in jobs
            ]
        answer = (
            _text(language, "Open jobs that fit your largest available vehicle:", "Kazi zilizo wazi zinazotoshea gari lako kubwa zaidi:")
            + "\n" + "\n".join(f"• {entry}" for entry in entries)
            if entries else
            _text(language, "I couldn't find open jobs that fit your available vehicles.",
                  "Sijaona kazi zilizo wazi zinazotoshea magari yako yanayopatikana.")
        )
        return answer, [
            _text(language, "Open ShambaRoute delivery jobs", "Kazi za usafirishaji zilizo wazi za ShambaRoute"),
            _text(language, "Your available vehicle capacity", "Uwezo wa magari yako yanayopatikana"),
        ]

    if user.role == "buyer":
        answer = _text(
            language,
            "Open Transport services from Browse to compare available carriers. For a specific product and quantity, ShambaRoute can show estimated fees and vehicle matches. I don't have route weather or rain-risk data.",
            "Fungua Huduma za usafiri kwenye Browse ili kulinganisha wasafirishaji. Kwa bidhaa na kiasi maalum, ShambaRoute inaweza kuonyesha makadirio ya gharama na magari yanayofaa. Sina taarifa za hali ya hewa au hatari ya mvua kwenye njia.",
        )
        return answer, [_text(language, "ShambaRoute transport marketplace", "Soko la usafiri la ShambaRoute")]
    return None


def answer_advisor_question(user, question, language):
    normalized = question.casefold()

    if any(term in normalized for term in ("mpesa", "m-pesa", "payment", "pay ", "malipo", "pesa")):
        return (
            _text(
                language,
                "ShambaRoute does not record or verify M-Pesa payments. Agree on payment details directly with the other party, and never share your M-Pesa PIN or one-time code here.",
                "ShambaRoute hairekodi wala kuthibitisha malipo ya M-Pesa. Kubaliana kuhusu malipo moja kwa moja na mhusika mwingine, na usishiriki PIN au nambari ya uthibitisho ya M-Pesa hapa.",
            ),
            [_text(language, "ShambaRoute platform features", "Vipengele vya jukwaa la ShambaRoute")],
        )

    if any(term in normalized for term in ("dispute", "complaint", "refund", "scam", "malalamiko", "mzozo")):
        return (
            _text(
                language,
                "I can't decide disputes. The app has no in-app dispute process listed, so keep relevant order details and contact an ShambaRoute administrator through your usual support channel.",
                "Siwezi kuamua migogoro. Programu haina utaratibu wa kushughulikia migogoro ulioorodheshwa ndani yake; hifadhi maelezo ya oda na wasiliana na msimamizi wa ShambaRoute kupitia njia yenu ya kawaida ya usaidizi.",
            ),
            [_text(language, "ShambaRoute platform features", "Vipengele vya jukwaa la ShambaRoute")],
        )

    if any(term in normalized for term in ("delivery code", "handover code", "verification code", "msimbo")):
        return (
            _text(
                language,
                "The delivery code is used to confirm handover in ShambaRoute. Share it with the transporter only when the goods are being handed over; don't post it in chat or share it early.",
                "Msimbo wa uwasilishaji hutumika kuthibitisha makabidhiano kwenye ShambaRoute. Mpe msafirishaji wakati bidhaa zinakabidhiwa tu; usiweke kwenye gumzo wala kuushiriki mapema.",
            ),
            [_text(language, "ShambaRoute order and delivery workflow", "Mchakato wa oda na uwasilishaji wa ShambaRoute")],
        )

    if any(term in normalized for term in ("rain", "weather", "forecast", "mvua", "hali ya hewa")):
        return (
            _text(
                language,
                "ShambaRoute doesn't provide weather or route-risk forecasts, so I can't verify rain risk. Check a current local weather service before planning a trip.",
                "ShambaRoute haitoi utabiri wa hali ya hewa au hatari za njia, kwa hivyo siwezi kuthibitisha hatari ya mvua. Angalia huduma ya hali ya hewa ya eneo lako kabla ya kupanga safari.",
            ),
            [_text(language, "ShambaRoute platform data availability", "Upatikanaji wa data ya ShambaRoute")],
        )

    if any(term in normalized for term in ("document", "documents", "certificate", "id card", "nyaraka", "cheti")):
        return (
            _text(
                language,
                "I can't verify a document checklist from ShambaRoute's records. No document requirements are listed in the app, so check with an ShambaRoute administrator before submitting sensitive documents.",
                "Siwezi kuthibitisha orodha ya nyaraka kutoka rekodi za ShambaRoute. Programu haijaorodhesha mahitaji ya nyaraka; wasiliana na msimamizi wa ShambaRoute kabla ya kutuma nyaraka nyeti.",
            ),
            [_text(language, "ShambaRoute platform features", "Vipengele vya jukwaa la ShambaRoute")],
        )

    if any(term in normalized for term in ("price", "prices", "market", "bei", "soko", "gharama")):
        return _answer_prices(question, language)

    if user.role == "buyer" and _is_order_quantity_question(question):
        return _answer_stock(user, question, language)

    if any(term in normalized for term in (
        "order", "sample", "delivery", "deliveries", "track", "oda", "sampuli", "fuatilia",
    )):
        order_answer = _answer_orders(user, language)
        if order_answer:
            if user.role in ("farmer", "manufacturer") and any(
                term in normalized for term in ("wait", "waiting", "while waiting", "subiri")
            ):
                return (
                    order_answer[0] + "\n" + _text(
                        language,
                        "While waiting, keep your listing stock and prices current, and reply to buyer questions in ShambaRoute Messages.",
                        "Unaposubiri, sasisha bidhaa zilizopo na bei, kisha jibu maswali ya wanunuzi kupitia Ujumbe wa ShambaRoute.",
                    ),
                    order_answer[1] + [_text(language, "ShambaRoute listing and messaging features", "Vipengele vya matangazo na ujumbe vya ShambaRoute")],
                )
            return order_answer
        if user.role == "transporter":
            jobs = DeliveryJob.objects.filter(transporter=user).select_related(
                "order__produce", "sample_request__produce"
            ).order_by("-created_at")[:5]
            if jobs:
                entries = [
                    f"{'Kazi' if language == 'sw' else 'Job'} {job.id}: {job.produce.name} · "
                    f"{SWAHILI_STATUSES.get(job.status, job.status) if language == 'sw' else job.status.replace('_', ' ')}"
                    for job in jobs
                ]
                return (
                    _text(language, "Your latest assigned deliveries:", "Kazi zako za hivi karibuni ulizopangiwa:")
                    + "\n" + "\n".join(f"• {entry}" for entry in entries),
                    [_text(language, "Your assigned ShambaRoute delivery jobs", "Kazi zako za uwasilishaji za ShambaRoute")],
                )
            return (
                _text(language, "You have no assigned deliveries in the platform records.",
                      "Huna kazi za uwasilishaji ulizopangiwa kwenye rekodi za jukwaa."),
                [_text(language, "Your assigned ShambaRoute delivery jobs", "Kazi zako za uwasilishaji za ShambaRoute")],
            )

    if any(term in normalized for term in (
        "transport", "carrier", "vehicle", "job", "fee", "usafiri", "gari", "mzigo",
        "return trip", "backload", "return load", "safari ya kurudi",
    )):
        transport_answer = _answer_transport(user, language)
        if transport_answer:
            if any(term in normalized for term in ("return trip", "backload", "return load", "safari ya kurudi")):
                return (
                    transport_answer[0] + "\n" + _text(
                        language,
                        "ShambaRoute doesn't currently record return-trip loads, so I can't match or verify a backload.",
                        "Kwa sasa ShambaRoute hairekodi mizigo ya safari ya kurudi, kwa hivyo siwezi kuthibitisha au kulinganisha mzigo wa kurudi.",
                    ),
                    transport_answer[1] + [_text(language, "ShambaRoute platform data availability", "Upatikanaji wa data ya ShambaRoute")],
                )
            return transport_answer

    if any(term in normalized for term in ("shelf", "keep", "expire", "fresh", "shelf life", "kuharibika", "hudumu")):
        products = _listings_for_user(user).order_by("name")
        matches = [product for product in products if _question_mentions(normalized, product.name)]
        if matches:
            lines = [
                (
                    f"{product.name}: muda wa kuhifadhi uliotajwa na muuzaji ni siku {product.shelf_life_days}"
                    if language == "sw"
                    else f"{product.name}: supplier-listed shelf life {product.shelf_life_days} days"
                )
                for product in matches[:5]
            ]
            answer = _text(
                language,
                "This is the shelf life recorded by the supplier, not a food-safety guarantee:",
                "Huu ni muda wa kuhifadhi uliowekwa na muuzaji, si dhamana ya usalama wa chakula:",
            ) + "\n" + "\n".join(f"• {line}" for line in lines)
        else:
            answer = _text(
                language,
                "I couldn't find a matching product with a recorded shelf-life value in the listings.",
                "Sijaona bidhaa inayolingana yenye muda wa kuhifadhi uliorekodiwa kwenye matangazo.",
            )
        return answer, [_text(language, "Supplier-provided ShambaRoute listing details", "Maelezo ya tangazo yaliyowekwa na muuzaji kwenye ShambaRoute")]

    if any(term in normalized for term in ("stock", "seller", "supplier", "available", "buy", "nunua", "bidhaa", "muuzaji")):
        return _answer_stock(user, question, language)

    if any(term in normalized for term in ("listing", "photo", "description", "harvest", "order", "tangazo", "picha", "maelezo")):
        if user.role in ("farmer", "manufacturer"):
            listings = list(Produce.objects.filter(farmer=user, is_active=True, quantity_kg__gt=0).prefetch_related("images"))
            tips = []
            for product in listings[:5]:
                missing = []
                if not product.description.strip():
                    missing.append("a clear description")
                if not product.photo_url and not product.images.exists():
                    missing.append("a product photo")
                if missing:
                    if language == "sw":
                        missing_sw = [
                            "maelezo wazi" if item == "a clear description" else "picha ya bidhaa"
                            for item in missing
                        ]
                        tips.append(f"{product.name}: ongeza {' na '.join(missing_sw)}")
                    else:
                        tips.append(f"{product.name}: add {' and '.join(missing)}")
            answer = "\n".join(tips) if tips else _text(
                language,
                "Your active listings already include descriptions and photos. Keep stock and prices up to date, and use ShambaRoute messages to answer buyer questions.",
                "Matangazo yako yanayotumika tayari yana maelezo na picha. Sasisha bidhaa zilizopo na bei, kisha tumia ujumbe wa ShambaRoute kujibu maswali ya wanunuzi.",
            )
            return answer, [
                _text(language, "Your active ShambaRoute listings", "Matangazo yako yanayotumika ya ShambaRoute"),
                _text(language, "ShambaRoute messaging features", "Vipengele vya ujumbe vya ShambaRoute"),
            ]

    return (
        _text(
            language,
            "I can't verify an answer from ShambaRoute's records for that question yet. Try asking about listing prices, available stock, your orders, transport jobs, delivery codes, or platform payment support.",
            "Bado siwezi kuthibitisha jibu la swali hilo kutoka rekodi za ShambaRoute. Uliza kuhusu bei za matangazo, bidhaa zilizopo, oda zako, kazi za usafiri, misimbo ya uwasilishaji, au malipo kwenye jukwaa.",
        ),
        [],
    )


@api_view(["POST"])
def trusted_advisor(request):
    serializer = AdvisorQuestionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    answer, sources = answer_advisor_question(
        request.user,
        serializer.validated_data["question"],
        serializer.validated_data["language"],
    )
    return Response({"answer": answer, "sources": sources})
