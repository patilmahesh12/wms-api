from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, Location, Pallet, StockEvent, Shuttle, OccupancySnapshot


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    fieldsets = BaseUserAdmin.fieldsets + (
        ('WMS Role', {'fields': ('role',)}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('WMS Role', {'fields': ('role',)}),
    )
    list_display = ('username', 'email', 'role', 'is_staff', 'is_active')
    list_filter = ('role', 'is_staff', 'is_active')


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ('code', 'column', 'row', 'is_transfer_point')
    list_filter = ('is_transfer_point', 'column', 'row')
    search_fields = ('code',)


@admin.register(Pallet)
class PalletAdmin(admin.ModelAdmin):
    list_display = (
        'pallet_number',
        'barcode',
        'item_name',
        'quantity',
        'location',
        'status',
        'loaded_at',
        'unloaded_at',
    )
    list_filter = ('status', 'location')
    search_fields = ('pallet_number', 'barcode', 'item_name')


@admin.register(StockEvent)
class StockEventAdmin(admin.ModelAdmin):
    list_display = ('pallet', 'event_type', 'location', 'performed_by', 'timestamp')
    list_filter = ('event_type', 'location')
    search_fields = ('pallet__pallet_number', 'performed_by__username')


@admin.register(Shuttle)
class ShuttleAdmin(admin.ModelAdmin):
    list_display = ('identifier', 'status', 'battery_percent')
    list_filter = ('status',)


@admin.register(OccupancySnapshot)
class OccupancySnapshotAdmin(admin.ModelAdmin):
    list_display = ('date', 'occupied_count', 'free_count')
    ordering = ('-date',)
