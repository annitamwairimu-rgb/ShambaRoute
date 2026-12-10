from rest_framework import serializers
from .models import User


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = [
            "id", "username", "password", "role", "first_name", "last_name", "email",
            "phone", "county", "latitude", "longitude", "landmark", "business_name",
            "entity_type", "town", "products_or_needs", "capacity_or_volume", "vehicle_or_use_case",
        ]

    def validate_role(self, value):
        if value == User.Role.ADMIN:
            raise serializers.ValidationError("You cannot register as admin.")
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id", "username", "role", "first_name", "last_name", "email", "phone", "county",
            "latitude", "longitude", "landmark", "business_name", "entity_type", "town",
            "products_or_needs", "capacity_or_volume", "vehicle_or_use_case",
            "is_verified", "is_directory_visible",
        ]
        read_only_fields = ["id", "username", "role", "is_verified"]


class BuyerDirectorySerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "full_name", "email", "phone", "business_name", "entity_type",
            "county", "town", "products_or_needs", "capacity_or_volume",
            "vehicle_or_use_case", "is_verified", "directory_rating",
        ]

    def get_full_name(self, user):
        return user.get_full_name() or user.username
