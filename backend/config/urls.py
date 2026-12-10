from django.contrib import admin
from django.conf import settings
from django.urls import include, path
from django.conf.urls.static import static
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.views import BuyerDirectoryView, MeView, RegisterView
from logistics.views import JobViewSet, VehicleViewSet
from marketplace.advisor import trusted_advisor
from marketplace.views import (
    ChatMessageViewSet, ChatThreadViewSet, OrderViewSet, ProduceViewSet,
    ReviewViewSet, SampleRequestViewSet, mpesa_callback, mpesa_settlement_callback, price_board,
)

router = DefaultRouter()
router.register("produce", ProduceViewSet, basename="produce")
router.register("orders", OrderViewSet, basename="orders")
router.register("sample-requests", SampleRequestViewSet, basename="sample-requests")
router.register("messages", ChatMessageViewSet, basename="messages")
router.register("chat-threads", ChatThreadViewSet, basename="chat-threads")
router.register("reviews", ReviewViewSet, basename="reviews")
router.register("jobs", JobViewSet, basename="jobs")
router.register("vehicles", VehicleViewSet, basename="vehicles")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/register/", RegisterView.as_view()),
    path("api/auth/token/", TokenObtainPairView.as_view()),
    path("api/auth/token/refresh/", TokenRefreshView.as_view()),
    path("api/auth/me/", MeView.as_view()),
    path("api/buyers/", BuyerDirectoryView.as_view()),
    path("api/price-board/", price_board),
    path("api/advisor/", trusted_advisor),
    path("api/payments/callback/", mpesa_callback),
    path("api/settlements/callback/", mpesa_settlement_callback),
    path("api/", include(router.urls)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
