from datetime import date, timedelta
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.core.management import call_command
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


class UserModelTests(TestCase):
    def test_user_roles_and_helpers(self):
        admin = User.objects.create_user(username='admin_u', password='pw', role=User.Role.ADMIN)
        auditor = User.objects.create_user(username='auditor_u', password='pw', role=User.Role.AUDITOR)
        technician = User.objects.create_user(username='tech_u', password='pw', role=User.Role.TECHNICIAN)

        self.assertTrue(admin.is_wms_admin)
        self.assertFalse(admin.is_auditor)
        self.assertFalse(admin.is_technician)

        self.assertFalse(auditor.is_wms_admin)
        self.assertTrue(auditor.is_auditor)
        self.assertFalse(auditor.is_technician)

        self.assertFalse(technician.is_wms_admin)
        self.assertFalse(technician.is_auditor)
        self.assertTrue(technician.is_technician)


class LocationModelTests(TestCase):
    def test_location_creation_and_transfer_point(self):
        a1 = Location.objects.create(code='A1', column='A', row=1, is_transfer_point=True)
        b2 = Location.objects.create(code='B2', column='B', row=2, is_transfer_point=False)

        self.assertTrue(a1.is_transfer_point)
        self.assertFalse(b2.is_transfer_point)

    def test_unique_column_row(self):
        Location.objects.create(code='B2', column='B', row=2)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Location.objects.create(code='B2_DUP', column='B', row=2)


class PalletModelConstraintsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tech', password='pw', role=User.Role.TECHNICIAN)
        self.loc_b2 = Location.objects.create(code='B2', column='B', row=2)
        self.loc_b3 = Location.objects.create(code='B3', column='B', row=3)

    def test_quantity_must_be_greater_than_zero(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number='PLT-001',
                    barcode='BC-001',
                    item_name='Item 1',
                    quantity=0,
                    location=self.loc_b2,
                    status=PalletStatus.IN_STOCK,
                    loaded_by=self.user,
                )

    def test_unique_in_stock_pallet_per_location(self):
        Pallet.objects.create(
            pallet_number='PLT-001',
            barcode='BC-001',
            item_name='Item 1',
            quantity=10,
            location=self.loc_b2,
            status=PalletStatus.IN_STOCK,
            loaded_by=self.user,
        )
        # Attempt to put another in_stock pallet at B2 should fail
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number='PLT-002',
                    barcode='BC-002',
                    item_name='Item 2',
                    quantity=20,
                    location=self.loc_b2,
                    status=PalletStatus.IN_STOCK,
                    loaded_by=self.user,
                )

    def test_removed_pallet_frees_location(self):
        p1 = Pallet.objects.create(
            pallet_number='PLT-001',
            barcode='BC-001',
            item_name='Item 1',
            quantity=10,
            location=self.loc_b2,
            status=PalletStatus.IN_STOCK,
            loaded_by=self.user,
        )
        # Mark pallet as removed
        p1.status = PalletStatus.REMOVED
        p1.unloaded_at = timezone.now()
        p1.unloaded_by = self.user
        p1.save()

        # Now location B2 can hold another in_stock pallet
        p2 = Pallet.objects.create(
            pallet_number='PLT-002',
            barcode='BC-002',
            item_name='Item 2',
            quantity=20,
            location=self.loc_b2,
            status=PalletStatus.IN_STOCK,
            loaded_by=self.user,
        )
        self.assertEqual(Pallet.objects.count(), 2)
        self.assertEqual(Pallet.objects.filter(status=PalletStatus.IN_STOCK).count(), 1)
        self.assertEqual(Pallet.objects.filter(status=PalletStatus.REMOVED).count(), 1)

    def test_unique_in_stock_pallet_number_and_barcode(self):
        Pallet.objects.create(
            pallet_number='PLT-001',
            barcode='BC-001',
            item_name='Item 1',
            quantity=10,
            location=self.loc_b2,
            status=PalletStatus.IN_STOCK,
            loaded_by=self.user,
        )
        # Duplicate pallet_number among in_stock fails
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number='PLT-001',
                    barcode='BC-002',
                    item_name='Item 2',
                    quantity=20,
                    location=self.loc_b3,
                    status=PalletStatus.IN_STOCK,
                    loaded_by=self.user,
                )

        # Duplicate barcode among in_stock fails
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number='PLT-002',
                    barcode='BC-001',
                    item_name='Item 2',
                    quantity=20,
                    location=self.loc_b3,
                    status=PalletStatus.IN_STOCK,
                    loaded_by=self.user,
                )


class HealthCheckEndpointTests(TestCase):
    def test_health_check_returns_200_json(self):
        response = self.client.get('/health/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


class SeedDemoCommandTests(TestCase):
    def test_seed_demo_idempotence(self):
        import os
        os.environ['EVAL_ADMIN_USERNAME'] = 'demo_admin'
        os.environ['EVAL_ADMIN_PASSWORD'] = 'test-admin-pw-1234'
        os.environ['EVAL_AUDITOR_USERNAME'] = 'demo_auditor'
        os.environ['EVAL_AUDITOR_PASSWORD'] = 'test-auditor-pw-1234'
        os.environ['EVAL_TECHNICIAN_USERNAME'] = 'demo_technician'
        os.environ['EVAL_TECHNICIAN_PASSWORD'] = 'test-technician-pw-1234'

        # First run
        call_command('seed_demo')
        users_count_1 = User.objects.count()
        loc_count_1 = Location.objects.count()
        shuttle_count_1 = Shuttle.objects.count()
        pallets_count_1 = Pallet.objects.count()
        snapshots_count_1 = OccupancySnapshot.objects.count()

        self.assertEqual(loc_count_1, 25)
        self.assertEqual(shuttle_count_1, 1)
        self.assertEqual(pallets_count_1, 5)
        self.assertEqual(snapshots_count_1, 7)
        self.assertEqual(users_count_1, 3)

        # Second run
        call_command('seed_demo')
        self.assertEqual(User.objects.count(), users_count_1)
        self.assertEqual(Location.objects.count(), loc_count_1)
        self.assertEqual(Shuttle.objects.count(), shuttle_count_1)
        self.assertEqual(Pallet.objects.count(), pallets_count_1)
        self.assertEqual(OccupancySnapshot.objects.count(), snapshots_count_1)
