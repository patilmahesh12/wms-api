from django.db import models
from django.contrib.auth.models import AbstractUser
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone


class User(AbstractUser):
    """
    Custom user model for WMS with role-based access control.
    Roles:
      - admin: Access every feature (user admin, audit dashboard, stock operations).
      - auditor: Inspect occupancy and pallet placement (read-only dashboard).
      - technician: Perform pallet loading and unloading.
    """
    class Role(models.TextChoices):
        ADMIN = 'admin', 'Admin'
        AUDITOR = 'auditor', 'Auditor'
        TECHNICIAN = 'technician', 'Technician'

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.TECHNICIAN,
        help_text="Role within the warehouse management system"
    )

    @property
    def is_wms_admin(self) -> bool:
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_auditor(self) -> bool:
        return self.role == self.Role.AUDITOR

    @property
    def is_technician(self) -> bool:
        return self.role == self.Role.TECHNICIAN

    def __str__(self):
        return f"{self.username} ({self.role})"


class Location(models.Model):
    """
    Warehouse floor 5x5 grid locations.
    Columns: A-E, Rows: 1-5.
    A1 is the transfer point (is_transfer_point=True).
    The other 24 locations are storage locations (is_transfer_point=False).
    """
    code = models.CharField(max_length=5, unique=True, help_text="Location code e.g. A1, B2")
    column = models.CharField(max_length=1, help_text="Column letter A-E")
    row = models.PositiveSmallIntegerField(help_text="Row number 1-5")
    is_transfer_point = models.BooleanField(
        default=False,
        help_text="True only for A1 transfer point"
    )

    class Meta:
        ordering = ['row', 'column']
        constraints = [
            models.UniqueConstraint(fields=['column', 'row'], name='unique_location_column_row'),
        ]

    def __str__(self):
        return f"{self.code}{' (Transfer Point)' if self.is_transfer_point else ''}"


class PalletStatus(models.TextChoices):
    IN_STOCK = 'in_stock', 'In Stock'
    REMOVED = 'removed', 'Removed'


class Pallet(models.Model):
    """
    Pallet stored in the warehouse.
    Keeps history row even after removal (status='removed').
    """
    pallet_number = models.CharField(max_length=50)
    barcode = models.CharField(max_length=50)
    item_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    location = models.ForeignKey(
        Location,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='pallets'
    )
    status = models.CharField(
        max_length=20,
        choices=PalletStatus.choices,
        default=PalletStatus.IN_STOCK
    )
    loaded_at = models.DateTimeField(default=timezone.now)
    unloaded_at = models.DateTimeField(null=True, blank=True)
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='loaded_pallets'
    )
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='unloaded_pallets'
    )

    class Meta:
        ordering = ['-loaded_at']
        constraints = [
            # Check quantity > 0
            models.CheckConstraint(
                check=models.Q(quantity__gt=0),
                name='pallet_quantity_gt_zero'
            ),
            # In-stock pallets must have a location: status = 'removed' OR location IS NOT NULL
            models.CheckConstraint(
                check=models.Q(status='removed') | models.Q(location__isnull=False),
                name='in_stock_pallet_must_have_location'
            ),
            # At most ONE in_stock pallet per location
            models.UniqueConstraint(
                fields=['location'],
                condition=models.Q(status='in_stock'),
                name='unique_in_stock_pallet_per_location'
            ),
            # pallet_number unique among in_stock pallets
            models.UniqueConstraint(
                fields=['pallet_number'],
                condition=models.Q(status='in_stock'),
                name='unique_in_stock_pallet_number'
            ),
            # barcode unique among in_stock pallets
            models.UniqueConstraint(
                fields=['barcode'],
                condition=models.Q(status='in_stock'),
                name='unique_in_stock_barcode'
            ),
        ]

    def __str__(self):
        return f"Pallet {self.pallet_number} ({self.item_name}) - {self.status}"


class StockEventType(models.TextChoices):
    LOAD = 'load', 'Load'
    UNLOAD = 'unload', 'Unload'


class StockEvent(models.Model):
    """
    Audit log tracking all pallet load and unload operations.
    """
    pallet = models.ForeignKey(
        Pallet,
        on_delete=models.CASCADE,
        related_name='stock_events'
    )
    event_type = models.CharField(
        max_length=10,
        choices=StockEventType.choices
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name='stock_events'
    )
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='stock_events'
    )
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        performer = self.performed_by.username if self.performed_by else 'System'
        return f"{self.event_type.upper()} pallet {self.pallet.pallet_number} at {self.location.code} by {performer} ({self.timestamp})"


class ShuttleStatus(models.TextChoices):
    IDLE = 'idle', 'Idle'
    MOVING = 'moving', 'Moving'
    CHARGING = 'charging', 'Charging'
    ERROR = 'error', 'Error'


class Shuttle(models.Model):
    """
    Automated shuttle transporting pallets between transfer point A1 and storage locations.
    """
    identifier = models.CharField(max_length=50, unique=True)
    status = models.CharField(
        max_length=20,
        choices=ShuttleStatus.choices,
        default=ShuttleStatus.IDLE
    )
    battery_percent = models.IntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        default=100
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                check=models.Q(battery_percent__gte=0) & models.Q(battery_percent__lte=100),
                name='shuttle_battery_percent_range'
            ),
        ]

    def __str__(self):
        return f"{self.identifier} ({self.status}, {self.battery_percent}%)"


class OccupancySnapshot(models.Model):
    """
    End-of-day count of occupied vs free STORAGE locations (24 total, A1 excluded).
    Today's value is computed live in the application and not stored here.
    """
    date = models.DateField(unique=True)
    occupied_count = models.PositiveSmallIntegerField()
    free_count = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ['date']
        constraints = [
            models.CheckConstraint(
                check=models.Q(occupied_count__gte=0) & models.Q(free_count__gte=0),
                name='snapshot_counts_non_negative'
            ),
        ]

    def __str__(self):
        return f"{self.date}: {self.occupied_count} occupied, {self.free_count} free"
