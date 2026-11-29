import os
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from django.utils import timezone
from warehouse.models import (
    Location,
    Pallet,
    PalletStatus,
    StockEvent,
    StockEventType,
    Shuttle,
    ShuttleStatus,
    OccupancySnapshot,
)

User = get_user_model()


class Command(BaseCommand):
    help = "Seed demo data idempotently: users, 25 locations, shuttle, sample pallets, and 7-day occupancy snapshots."

    def handle(self, *args, **options):
        self.stdout.write("Starting idempotent demo seeding...")

        # 1. Seed Demo Users
        # Reads env vars: EVAL_ADMIN_*, EVAL_AUDITOR_*, EVAL_TECHNICIAN_*
        user_specs = [
            {
                'role': User.Role.ADMIN,
                'username_env': 'EVAL_ADMIN_USERNAME',
                'password_env': 'EVAL_ADMIN_PASSWORD',
                'default_username': 'demo_admin',
                'is_staff': True,
                'is_superuser': True,
            },
            {
                'role': User.Role.AUDITOR,
                'username_env': 'EVAL_AUDITOR_USERNAME',
                'password_env': 'EVAL_AUDITOR_PASSWORD',
                'default_username': 'demo_auditor',
                'is_staff': False,
                'is_superuser': False,
            },
            {
                'role': User.Role.TECHNICIAN,
                'username_env': 'EVAL_TECHNICIAN_USERNAME',
                'password_env': 'EVAL_TECHNICIAN_PASSWORD',
                'default_username': 'demo_technician',
                'is_staff': False,
                'is_superuser': False,
            },
        ]

        created_or_updated_users = {}
        for spec in user_specs:
            role = spec['role']
            username = os.environ.get(spec['username_env'], '').strip() or spec['default_username']
            password = os.environ.get(spec['password_env'], '').strip()

            if not password:
                self.stdout.write(
                    self.style.WARNING(
                        f"Warning: Missing password environment variable '{spec['password_env']}'. "
                        f"Skipping demo user '{username}' ({role})."
                    )
                )
                continue

            user = User.objects.filter(username=username).first()
            if user:
                user.role = role
                user.is_staff = spec['is_staff']
                user.is_superuser = spec['is_superuser']
                user.set_password(password)
                user.save()
                self.stdout.write(f"Updated user '{username}' with role '{role}'.")
            else:
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    role=role,
                    is_staff=spec['is_staff'],
                    is_superuser=spec['is_superuser'],
                )
                self.stdout.write(f"Created user '{username}' with role '{role}'.")
            created_or_updated_users[role] = user

        # 2. Seed 25 Locations (A1-E5)
        # Exactly 25 rows: A1 is transfer point, all others are storage locations.
        columns = ['A', 'B', 'C', 'D', 'E']
        rows = [1, 2, 3, 4, 5]
        locations_by_code = {}
        for col in columns:
            for row in rows:
                code = f"{col}{row}"
                is_transfer = (col == 'A' and row == 1)
                loc, _ = Location.objects.update_or_create(
                    code=code,
                    defaults={
                        'column': col,
                        'row': row,
                        'is_transfer_point': is_transfer,
                    }
                )
                locations_by_code[code] = loc

        self.stdout.write(f"Seeded {len(locations_by_code)} locations (A1 is transfer point, 24 storage locations).")

        # 3. Seed Shuttle (SHUTTLE-01, idle, 87%)
        shuttle, _ = Shuttle.objects.update_or_create(
            identifier='SHUTTLE-01',
            defaults={
                'status': ShuttleStatus.IDLE,
                'battery_percent': 87,
            }
        )
        self.stdout.write(f"Seeded shuttle '{shuttle.identifier}' ({shuttle.status}, {shuttle.battery_percent}%).")

        # 4. Seed Sample Pallets in Storage Locations
        # Determine user for loaded_by
        load_user = (
            created_or_updated_users.get(User.Role.TECHNICIAN)
            or created_or_updated_users.get(User.Role.ADMIN)
            or User.objects.filter(is_active=True).first()
        )
        if not load_user:
            # Fallback inactive system user if no users seeded or exist
            load_user, _ = User.objects.get_or_create(
                username='system_seed',
                defaults={'role': User.Role.ADMIN, 'is_active': False}
            )

        sample_pallets = [
            {
                'pallet_number': 'PLT-1001',
                'barcode': 'BC-1001',
                'item_name': 'Industrial Bearings',
                'quantity': 120,
                'location_code': 'B2',
            },
            {
                'pallet_number': 'PLT-1002',
                'barcode': 'BC-1002',
                'item_name': 'Hydraulic Pumps',
                'quantity': 45,
                'location_code': 'B3',
            },
            {
                'pallet_number': 'PLT-1003',
                'barcode': 'BC-1003',
                'item_name': 'Copper Wiring Spools',
                'quantity': 80,
                'location_code': 'C1',
            },
            {
                'pallet_number': 'PLT-1004',
                'barcode': 'BC-1004',
                'item_name': 'Steel Fasteners',
                'quantity': 350,
                'location_code': 'D4',
            },
            {
                'pallet_number': 'PLT-1005',
                'barcode': 'BC-1005',
                'item_name': 'Control Panels',
                'quantity': 15,
                'location_code': 'E5',
            },
        ]

        now = timezone.now()
        seeded_pallet_count = 0
        for p_data in sample_pallets:
            loc = locations_by_code[p_data['location_code']]
            pallet, created = Pallet.objects.update_or_create(
                pallet_number=p_data['pallet_number'],
                defaults={
                    'barcode': p_data['barcode'],
                    'item_name': p_data['item_name'],
                    'quantity': p_data['quantity'],
                    'location': loc,
                    'status': PalletStatus.IN_STOCK,
                    'loaded_by': load_user,
                    'unloaded_by': None,
                    'unloaded_at': None,
                }
            )
            # Create corresponding audit StockEvent if not already present
            StockEvent.objects.get_or_create(
                pallet=pallet,
                event_type=StockEventType.LOAD,
                defaults={
                    'location': loc,
                    'performed_by': load_user,
                    'timestamp': now - timedelta(hours=2),
                }
            )
            seeded_pallet_count += 1

        self.stdout.write(f"Seeded {seeded_pallet_count} sample pallets in storage locations.")

        # 5. Seed 7 Days of Deterministic OccupancySnapshot History
        # Definition: End-of-day count of occupied vs free STORAGE locations (24 total, A1 excluded).
        # Today's value is computed live in the application and not stored.
        # The last historical day (yesterday) is consistent with the current state (5 occupied, 19 free).
        # Fixed, deterministic historical numbers (no randomness):
        today = timezone.now().date()
        history_data = [
            (7, 2, 22),  # T-7: 2 occupied, 22 free (sum = 24)
            (6, 3, 21),  # T-6: 3 occupied, 21 free (sum = 24)
            (5, 3, 21),  # T-5: 3 occupied, 21 free (sum = 24)
            (4, 4, 20),  # T-4: 4 occupied, 20 free (sum = 24)
            (3, 4, 20),  # T-3: 4 occupied, 20 free (sum = 24)
            (2, 5, 19),  # T-2: 5 occupied, 19 free (sum = 24)
            (1, 5, 19),  # T-1 (yesterday): 5 occupied, 19 free -> consistent with current state!
        ]

        for days_ago, occupied, free in history_data:
            snapshot_date = today - timedelta(days=days_ago)
            OccupancySnapshot.objects.update_or_create(
                date=snapshot_date,
                defaults={
                    'occupied_count': occupied,
                    'free_count': free,
                }
            )

        self.stdout.write("Seeded 7 days of deterministic OccupancySnapshot history.")
        self.stdout.write(self.style.SUCCESS("Demo seeding completed successfully."))
