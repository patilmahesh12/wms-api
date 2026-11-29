from rest_framework import serializers
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from warehouse.models import (
    Location,
    Pallet,
    PalletStatus,
    StockEvent,
    StockEventType,
    Shuttle,
    OccupancySnapshot,
)

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    """
    Serializer for viewing users.
    """
    class Meta:
        model = User
        fields = ['id', 'username', 'role', 'is_active', 'date_joined', 'last_login']
        read_only_fields = ['id', 'date_joined', 'last_login']


class UserCreateSerializer(serializers.Serializer):
    """
    Serializer for admin user creation.
    Admin can create only auditor or technician roles via API.
    """
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True)
    role = serializers.ChoiceField(choices=[('auditor', 'Auditor'), ('technician', 'Technician')])

    def validate_username(self, value):
        val = value.strip()
        if not val:
            raise serializers.ValidationError("Username cannot be blank.")
        if User.objects.filter(username__iexact=val).exists():
            raise serializers.ValidationError("A user with this username already exists.")
        return val

    def validate_password(self, value):
        validate_password(value)
        return value


class UserUpdateSerializer(serializers.Serializer):
    """
    Serializer for admin patching user (role, is_active).
    Admin can assign only auditor or technician roles via API.
    """
    role = serializers.ChoiceField(choices=[('auditor', 'Auditor'), ('technician', 'Technician')], required=False)
    is_active = serializers.BooleanField(required=False)


class SetPasswordSerializer(serializers.Serializer):
    """
    Serializer for admin setting user password.
    """
    password = serializers.CharField(write_only=True)

    def validate_password(self, value):
        validate_password(value)
        return value


class ShuttleSerializer(serializers.ModelSerializer):
    """
    Serializer for shuttle status.
    """
    class Meta:
        model = Shuttle
        fields = ['identifier', 'status', 'battery_percent']


class PalletDetailSerializer(serializers.ModelSerializer):
    """
    Serializer for full pallet details.
    """
    location = serializers.CharField(source='location.code', allow_null=True)
    loaded_by = serializers.CharField(source='loaded_by.username', allow_null=True)
    unloaded_by = serializers.CharField(source='unloaded_by.username', allow_null=True)

    class Meta:
        model = Pallet
        fields = [
            'id',
            'pallet_number',
            'barcode',
            'item_name',
            'quantity',
            'location',
            'status',
            'loaded_at',
            'loaded_by',
            'unloaded_at',
            'unloaded_by',
        ]


class PalletLoadSerializer(serializers.Serializer):
    """
    Serializer for loading a pallet into a warehouse storage location.
    Quantity must be an integer between 1 and 100000.
    Strings must be trimmed and non-empty.
    """
    pallet_number = serializers.CharField(max_length=50)
    barcode = serializers.CharField(max_length=50)
    item_name = serializers.CharField(max_length=200)
    quantity = serializers.IntegerField(min_value=1, max_value=100000)
    destination = serializers.CharField(max_length=10)

    def to_internal_value(self, data):
        # Strict quantity validation: reject booleans, floats, strings
        raw_qty = data.get('quantity')
        if raw_qty is not None:
            if isinstance(raw_qty, bool) or not isinstance(raw_qty, int):
                raise serializers.ValidationError({
                    "quantity": "Quantity must be an integer between 1 and 100000 (floats/strings/booleans not accepted)."
                })
        return super().to_internal_value(data)

    def validate_pallet_number(self, value):
        val = value.strip()
        if not val:
            raise serializers.ValidationError("Pallet number cannot be blank.")
        return val

    def validate_barcode(self, value):
        val = value.strip()
        if not val:
            raise serializers.ValidationError("Barcode cannot be blank.")
        return val

    def validate_item_name(self, value):
        val = value.strip()
        if not val:
            raise serializers.ValidationError("Item name cannot be blank.")
        return val

    def validate_destination(self, value):
        val = value.strip().upper()
        if not val:
            raise serializers.ValidationError("Destination location code cannot be blank.")
        return val


class StockEventSerializer(serializers.ModelSerializer):
    pallet_number = serializers.CharField(source='pallet.pallet_number')
    item_name = serializers.CharField(source='pallet.item_name')
    location_code = serializers.CharField(source='location.code')
    performed_by = serializers.CharField(source='performed_by.username', allow_null=True)

    class Meta:
        model = StockEvent
        fields = [
            'id',
            'event_type',
            'pallet_number',
            'item_name',
            'location_code',
            'performed_by',
            'timestamp',
        ]
