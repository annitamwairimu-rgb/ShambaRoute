from django.shortcuts import render

# Create your views here.
from django.db.models import Q
from rest_framework.generics import CreateAPIView, ListAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import AllowAny
from .models import User
from .permissions import role_required
from .serializers import BuyerDirectorySerializer, RegisterSerializer, UserSerializer


class RegisterView(CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]


class MeView(RetrieveUpdateAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class BuyerDirectoryView(ListAPIView):
    serializer_class = BuyerDirectorySerializer
    permission_classes = [role_required(User.Role.FARMER, User.Role.MANUFACTURER)]

    def get_queryset(self):
        queryset = User.objects.filter(
            role=User.Role.BUYER,
            is_active=True,
            is_directory_visible=True,
        )
        search = self.request.query_params.get("search", "").strip()
        county = self.request.query_params.get("county", "").strip()
        if search:
            queryset = queryset.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(business_name__icontains=search)
                | Q(entity_type__icontains=search)
                | Q(products_or_needs__icontains=search)
                | Q(capacity_or_volume__icontains=search)
                | Q(town__icontains=search)
                | Q(county__icontains=search)
            )
        if county:
            queryset = queryset.filter(county__icontains=county)
        return queryset.order_by("-is_verified", "-directory_rating", "county", "business_name")
