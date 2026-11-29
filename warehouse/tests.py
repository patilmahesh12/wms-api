from datetime import timedelta
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.authtoken.models import Token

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

    def test_in_stock_pallet_must_have_location(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number='PLT-NOLOC',
                    barcode='BC-NOLOC',
                    item_name='Item No Loc',
                    quantity=10,
                    location=None,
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
        p1.status = PalletStatus.REMOVED
        p1.unloaded_at = timezone.now()
        p1.unloaded_by = self.user
        p1.save()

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


class AuthAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = 'secure-password-1234'
        self.admin = User.objects.create_user(
            username='admin_test',
            password=self.password,
            role=User.Role.ADMIN
        )
        self.inactive_user = User.objects.create_user(
            username='inactive_test',
            password=self.password,
            role=User.Role.TECHNICIAN,
            is_active=False
        )

    def test_health_check_unauthenticated(self):
        res = self.client.get('/health/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"status": "ok"})

    def test_login_success(self):
        res = self.client.post('/api/auth/login/', {
            'username': 'admin_test',
            'password': self.password,
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn('token', data)
        self.assertEqual(data['user']['username'], 'admin_test')
        self.assertEqual(data['user']['role'], 'admin')

    def test_login_inactive_user_rejected(self):
        res = self.client.post('/api/auth/login/', {
            'username': 'inactive_test',
            'password': self.password,
        })
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()['error']['code'], 'user_inactive')

    def test_login_invalid_credentials(self):
        res = self.client.post('/api/auth/login/', {
            'username': 'admin_test',
            'password': 'wrong-password',
        })
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()['error']['code'], 'invalid_credentials')

    def test_auth_me_and_logout(self):
        token, _ = Token.objects.get_or_create(user=self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

        res = self.client.get('/api/auth/me/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['username'], 'admin_test')

        logout_res = self.client.post('/api/auth/logout/')
        self.assertEqual(logout_res.status_code, 200)

        # Subsequent authenticated request fails with 401
        res_after = self.client.get('/api/auth/me/')
        self.assertEqual(res_after.status_code, 401)


class WarehouseAPIFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(username='admin', password='pw', role=User.Role.ADMIN)
        self.auditor = User.objects.create_user(username='auditor', password='pw', role=User.Role.AUDITOR)
        self.technician = User.objects.create_user(username='tech', password='pw', role=User.Role.TECHNICIAN)

        self.token_admin, _ = Token.objects.get_or_create(user=self.admin)
        self.token_auditor, _ = Token.objects.get_or_create(user=self.auditor)
        self.token_tech, _ = Token.objects.get_or_create(user=self.technician)

        # Seed 25 locations
        for col in ['A', 'B', 'C', 'D', 'E']:
            for row in range(1, 6):
                code = f"{col}{row}"
                Location.objects.create(code=code, column=col, row=row, is_transfer_point=(code == 'A1'))

        Shuttle.objects.create(identifier='SHUTTLE-01', status=ShuttleStatus.IDLE, battery_percent=87)

    def auth_as(self, token):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_map_endpoint(self):
        self.auth_as(self.token_tech)
        res = self.client.get('/api/map/')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(len(data['locations']), 25)
        self.assertEqual(data['counts']['total_storage'], 24)
        self.assertEqual(data['counts']['occupied'], 0)
        self.assertEqual(data['counts']['free'], 24)

    def test_load_and_unload_flow(self):
        self.auth_as(self.token_tech)

        # 1. Successful load
        load_payload = {
            "pallet_number": "PLT-TEST-1",
            "barcode": "BC-TEST-1",
            "item_name": "Test Item",
            "quantity": 50,
            "destination": "B2"
        }
        res = self.client.post('/api/pallets/load/', load_payload, format='json')
        self.assertEqual(res.status_code, 201)
        pallet_id = res.json()['id']

        # 2. Load to occupied cell fails (409)
        res_occupied = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-TEST-2",
            "barcode": "BC-TEST-2",
            "item_name": "Test Item 2",
            "quantity": 25,
            "destination": "B2"
        }, format='json')
        self.assertEqual(res_occupied.status_code, 409)
        self.assertEqual(res_occupied.json()['error']['code'], 'location_occupied')

        # 3. Duplicate barcode fails (409)
        res_dup_bc = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-TEST-3",
            "barcode": "BC-TEST-1",
            "item_name": "Test Item 3",
            "quantity": 10,
            "destination": "C2"
        }, format='json')
        self.assertEqual(res_dup_bc.status_code, 409)
        self.assertEqual(res_dup_bc.json()['error']['code'], 'duplicate_barcode')

        # 4. Load to A1 fails (400)
        res_a1 = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-TEST-4",
            "barcode": "BC-TEST-4",
            "item_name": "Test Item 4",
            "quantity": 10,
            "destination": "A1"
        }, format='json')
        self.assertEqual(res_a1.status_code, 400)

        # 5. Bad quantity (0, float, negative) fails (400)
        res_zero = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-TEST-5",
            "barcode": "BC-TEST-5",
            "item_name": "Test Item 5",
            "quantity": 0,
            "destination": "C3"
        }, format='json')
        self.assertEqual(res_zero.status_code, 400)

        # Bad quantity float fails (400)
        res_float = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-TEST-5",
            "barcode": "BC-TEST-5",
            "item_name": "Test Item 5",
            "quantity": 12.5,
            "destination": "C3"
        }, format='json')
        self.assertEqual(res_float.status_code, 400)

        # Bad quantity string fails (400)
        res_str = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-TEST-5",
            "barcode": "BC-TEST-5",
            "item_name": "Test Item 5",
            "quantity": "50",
            "destination": "C3"
        }, format='json')
        self.assertEqual(res_str.status_code, 400)

        # 6. Unload success
        res_unload = self.client.post('/api/locations/B2/unload/')
        self.assertEqual(res_unload.status_code, 200)
        self.assertEqual(res_unload.json()['status'], 'removed')

        # 7. Unload already empty cell fails (409)
        res_unload_empty = self.client.post('/api/locations/B2/unload/')
        self.assertEqual(res_unload_empty.status_code, 409)
        self.assertEqual(res_unload_empty.json()['error']['code'], 'location_empty')

    def test_permission_matrix(self):
        # Auditor cannot load (403)
        self.auth_as(self.token_auditor)
        res_load = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-AUD",
            "barcode": "BC-AUD",
            "item_name": "Auditor Load",
            "quantity": 10,
            "destination": "C1"
        })
        self.assertEqual(res_load.status_code, 403)

        # Technician cannot view auditor dashboard (403)
        self.auth_as(self.token_tech)
        res_dash = self.client.get('/api/dashboard/')
        self.assertEqual(res_dash.status_code, 403)

        # Auditor CAN view dashboard (200)
        self.auth_as(self.token_auditor)
        res_dash_aud = self.client.get('/api/dashboard/')
        self.assertEqual(res_dash_aud.status_code, 200)

        # Technician cannot access user admin (403)
        self.auth_as(self.token_tech)
        res_users = self.client.get('/api/users/')
        self.assertEqual(res_users.status_code, 403)

        # Admin CAN access user admin (200)
        self.auth_as(self.token_admin)
        res_users_adm = self.client.get('/api/users/')
        self.assertEqual(res_users_adm.status_code, 200)

    def test_admin_user_management_rules(self):
        self.auth_as(self.token_admin)

        # 1. Admin self-demotion blocked (409)
        res_self_demote = self.client.patch(f'/api/users/{self.admin.id}/', {'role': 'technician'})
        self.assertEqual(res_self_demote.status_code, 409)

        # 2. Admin self-deactivation blocked (409)
        res_self_deact = self.client.delete(f'/api/users/{self.admin.id}/')
        self.assertEqual(res_self_deact.status_code, 409)

        # 3. Deactivating another user revokes their token
        target_token_key = self.token_tech.key
        res_deact = self.client.delete(f'/api/users/{self.technician.id}/')
        self.assertEqual(res_deact.status_code, 200)

        # Target user token stops working (401)
        self.auth_as(self.token_tech)
        res_check = self.client.get('/api/pallets/')
        self.assertEqual(res_check.status_code, 401)
