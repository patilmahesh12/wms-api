from datetime import datetime, date, time, timedelta
from unittest.mock import patch
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.utils import timezone
from config.settings import LOCAL_EVAL_SECRET_KEY, resolve_secret_key
from rest_framework.test import APITestCase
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


# ============================================================================
# 1. AUTHENTICATION & SESSION TESTS
# ============================================================================

class AuthAndSessionTests(APITestCase):
    def setUp(self):
        self.password = 'ValidPass1234!'
        self.active_user = User.objects.create_user(
            username='active_tech',
            password=self.password,
            role=User.Role.TECHNICIAN
        )
        self.inactive_user = User.objects.create_user(
            username='disabled_tech',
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
            'username': 'active_tech',
            'password': self.password
        }, format='json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn('token', data)
        self.assertEqual(data['user']['username'], 'active_tech')
        self.assertEqual(data['user']['role'], 'technician')

    def test_login_failure_invalid_credentials(self):
        res = self.client.post('/api/auth/login/', {
            'username': 'active_tech',
            'password': 'wrong-password'
        }, format='json')
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()['error']['code'], 'invalid_credentials')

    def test_login_inactive_user_rejected(self):
        res = self.client.post('/api/auth/login/', {
            'username': 'disabled_tech',
            'password': self.password
        }, format='json')
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()['error']['code'], 'user_inactive')

    def test_me_authenticated(self):
        token, _ = Token.objects.get_or_create(user=self.active_user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        res = self.client.get('/api/auth/me/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['username'], 'active_tech')
        self.assertEqual(res.json()['role'], 'technician')

    def test_logout_revokes_token(self):
        token, _ = Token.objects.get_or_create(user=self.active_user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        logout_res = self.client.post('/api/auth/logout/')
        self.assertEqual(logout_res.status_code, 200)

        # Subsequent call with the revoked token must fail with 401
        res_after = self.client.get('/api/auth/me/')
        self.assertEqual(res_after.status_code, 401)


# ============================================================================
# 2. FULL ROLE MATRIX TESTS
# ============================================================================

class RolePermissionMatrixTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='adm', password='pw', role=User.Role.ADMIN)
        self.auditor = User.objects.create_user(username='aud', password='pw', role=User.Role.AUDITOR)
        self.technician = User.objects.create_user(username='tec', password='pw', role=User.Role.TECHNICIAN)

        self.token_admin, _ = Token.objects.get_or_create(user=self.admin)
        self.token_auditor, _ = Token.objects.get_or_create(user=self.auditor)
        self.token_tech, _ = Token.objects.get_or_create(user=self.technician)

        # Setup 25 locations
        for col in ['A', 'B', 'C', 'D', 'E']:
            for row in range(1, 6):
                code = f"{col}{row}"
                Location.objects.create(code=code, column=col, row=row, is_transfer_point=(code == 'A1'))

        # Setup shuttle
        Shuttle.objects.create(identifier='SHUTTLE-01', status=ShuttleStatus.IDLE, battery_percent=87)

        # Pre-seed one pallet for unload tests
        loc_b2 = Location.objects.get(code='B2')
        Pallet.objects.create(
            pallet_number='PLT-PRE',
            barcode='BC-PRE',
            item_name='Pre-seeded Item',
            quantity=10,
            location=loc_b2,
            status=PalletStatus.IN_STOCK
        )

    def test_map_endpoint_permissions(self):
        # Admin: 200
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_admin.key}')
        self.assertEqual(self.client.get('/api/map/').status_code, 200)
        # Auditor: 200
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_auditor.key}')
        self.assertEqual(self.client.get('/api/map/').status_code, 200)
        # Technician: 200
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_tech.key}')
        self.assertEqual(self.client.get('/api/map/').status_code, 200)
        # Anonymous: 401
        self.client.credentials()
        self.assertEqual(self.client.get('/api/map/').status_code, 401)

    def test_pallets_list_permissions(self):
        for token in [self.token_admin, self.token_auditor, self.token_tech]:
            self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
            self.assertEqual(self.client.get('/api/pallets/').status_code, 200)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/pallets/').status_code, 401)

    def test_shuttle_permissions(self):
        for token in [self.token_admin, self.token_auditor, self.token_tech]:
            self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
            self.assertEqual(self.client.get('/api/shuttle/').status_code, 200)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/shuttle/').status_code, 401)

    def test_dashboard_permissions(self):
        # Admin: 200
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_admin.key}')
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 200)
        # Auditor: 200
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_auditor.key}')
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 200)
        # Technician: 403 Forbidden
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_tech.key}')
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 403)
        # Anonymous: 401
        self.client.credentials()
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 401)

    def test_load_permissions(self):
        payload = {
            "pallet_number": "PLT-LOAD-PERM",
            "barcode": "BC-LOAD-PERM",
            "item_name": "Valves",
            "quantity": 10,
            "destination": "C1"
        }
        # Auditor: 403
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_auditor.key}')
        self.assertEqual(self.client.post('/api/pallets/load/', payload, format='json').status_code, 403)
        # Anonymous: 401
        self.client.credentials()
        self.assertEqual(self.client.post('/api/pallets/load/', payload, format='json').status_code, 401)
        # Technician: 201
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_tech.key}')
        self.assertEqual(self.client.post('/api/pallets/load/', payload, format='json').status_code, 201)

    def test_unload_permissions(self):
        # Auditor: 403
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_auditor.key}')
        self.assertEqual(self.client.post('/api/locations/B2/unload/').status_code, 403)
        # Anonymous: 401
        self.client.credentials()
        self.assertEqual(self.client.post('/api/locations/B2/unload/').status_code, 401)
        # Technician: 200
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_tech.key}')
        self.assertEqual(self.client.post('/api/locations/B2/unload/').status_code, 200)

    def test_user_admin_permissions(self):
        # Technician: 403
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_tech.key}')
        self.assertEqual(self.client.get('/api/users/').status_code, 403)
        # Auditor: 403
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_auditor.key}')
        self.assertEqual(self.client.get('/api/users/').status_code, 403)
        # Anonymous: 401
        self.client.credentials()
        self.assertEqual(self.client.get('/api/users/').status_code, 401)
        # Admin: 200
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token_admin.key}')
        self.assertEqual(self.client.get('/api/users/').status_code, 200)


# ============================================================================
# 3. LOAD VALIDATION & CONCURRENCY TESTS
# ============================================================================

class LoadPalletValidationAndConcurrencyTests(APITestCase):
    def setUp(self):
        self.tech = User.objects.create_user(username='tech_loader', password='pw', role=User.Role.TECHNICIAN)
        self.token, _ = Token.objects.get_or_create(user=self.tech)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

        for col in ['A', 'B', 'C', 'D', 'E']:
            for row in range(1, 6):
                code = f"{col}{row}"
                Location.objects.create(code=code, column=col, row=row, is_transfer_point=(code == 'A1'))

    def test_load_success(self):
        payload = {
            "pallet_number": "PLT-101",
            "barcode": "BC-101",
            "item_name": "Hydraulic Seals",
            "quantity": 50,
            "destination": "B2"
        }
        res = self.client.post('/api/pallets/load/', payload, format='json')
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertEqual(data['pallet_number'], 'PLT-101')
        self.assertEqual(data['location'], 'B2')
        self.assertEqual(data['status'], 'in_stock')

        # Check stock event created
        event = StockEvent.objects.filter(pallet__pallet_number='PLT-101').first()
        self.assertIsNotNone(event)
        self.assertEqual(event.event_type, StockEventType.LOAD)
        self.assertEqual(event.performed_by, self.tech)

    def test_load_occupied_cell_returns_409(self):
        self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-101",
            "barcode": "BC-101",
            "item_name": "Item 1",
            "quantity": 10,
            "destination": "B2"
        }, format='json')

        res = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-102",
            "barcode": "BC-102",
            "item_name": "Item 2",
            "quantity": 20,
            "destination": "B2"
        }, format='json')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['error']['code'], 'location_occupied')

    def test_load_duplicate_pallet_number_returns_409(self):
        self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-DUP-NUM",
            "barcode": "BC-ORIGINAL",
            "item_name": "Item 1",
            "quantity": 10,
            "destination": "B2"
        }, format='json')

        res = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-DUP-NUM",
            "barcode": "BC-DIFFERENT",
            "item_name": "Item 2",
            "quantity": 20,
            "destination": "B3"
        }, format='json')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['error']['code'], 'duplicate_pallet_number')

    def test_load_duplicate_barcode_returns_409(self):
        self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-ORIGINAL",
            "barcode": "BC-DUP-BAR",
            "item_name": "Item 1",
            "quantity": 10,
            "destination": "B2"
        }, format='json')

        res = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-DIFFERENT",
            "barcode": "BC-DUP-BAR",
            "item_name": "Item 2",
            "quantity": 20,
            "destination": "B3"
        }, format='json')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['error']['code'], 'duplicate_barcode')

    def test_load_to_transfer_point_a1_returns_400(self):
        res = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-A1",
            "barcode": "BC-A1",
            "item_name": "Transfer Attempt",
            "quantity": 10,
            "destination": "A1"
        }, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['error']['code'], 'invalid_destination')

    def test_load_to_unknown_location_returns_404(self):
        res = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-Z9",
            "barcode": "BC-Z9",
            "item_name": "Nowhere",
            "quantity": 10,
            "destination": "Z9"
        }, format='json')
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.json()['error']['code'], 'location_not_found')

    def test_load_invalid_quantities(self):
        bad_quantities = [0, -1, 1.5, "abc", 100001]
        for q in bad_quantities:
            res = self.client.post('/api/pallets/load/', {
                "pallet_number": f"PLT-{q}",
                "barcode": f"BC-{q}",
                "item_name": "Bad Qty Test",
                "quantity": q,
                "destination": "C1"
            }, format='json')
            self.assertEqual(res.status_code, 400, f"Expected 400 for quantity {q}, got {res.status_code}")

    def test_load_blank_or_whitespace_strings(self):
        fields_to_test = ['pallet_number', 'barcode', 'item_name', 'destination']
        base_payload = {
            "pallet_number": "PLT-VALID",
            "barcode": "BC-VALID",
            "item_name": "Valid Item",
            "quantity": 10,
            "destination": "C1"
        }
        for f in fields_to_test:
            for blank_val in ["", "   "]:
                payload = dict(base_payload)
                payload[f] = blank_val
                res = self.client.post('/api/pallets/load/', payload, format='json')
                self.assertEqual(res.status_code, 400, f"Expected 400 for blank field {f}")

    def test_load_overlong_strings(self):
        # pallet_number > 50 chars
        res_plt = self.client.post('/api/pallets/load/', {
            "pallet_number": "P" * 51,
            "barcode": "BC-VALID",
            "item_name": "Valid Item",
            "quantity": 10,
            "destination": "C1"
        }, format='json')
        self.assertEqual(res_plt.status_code, 400)

        # barcode > 50 chars
        res_bc = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-VALID",
            "barcode": "B" * 51,
            "item_name": "Valid Item",
            "quantity": 10,
            "destination": "C1"
        }, format='json')
        self.assertEqual(res_bc.status_code, 400)

        # item_name > 200 chars
        res_item = self.client.post('/api/pallets/load/', {
            "pallet_number": "PLT-VALID",
            "barcode": "BC-VALID",
            "item_name": "I" * 201,
            "quantity": 10,
            "destination": "C1"
        }, format='json')
        self.assertEqual(res_item.status_code, 400)

    def test_load_missing_fields(self):
        required_fields = ['pallet_number', 'barcode', 'item_name', 'quantity', 'destination']
        base_payload = {
            "pallet_number": "PLT-VALID",
            "barcode": "BC-VALID",
            "item_name": "Valid Item",
            "quantity": 10,
            "destination": "C1"
        }
        for rf in required_fields:
            payload = dict(base_payload)
            del payload[rf]
            res = self.client.post('/api/pallets/load/', payload, format='json')
            self.assertEqual(res.status_code, 400, f"Expected 400 for missing field {rf}")

    def test_integrity_error_race_path(self):
        payload = {
            "pallet_number": "PLT-RACE",
            "barcode": "BC-RACE",
            "item_name": "Race Pallet",
            "quantity": 10,
            "destination": "C2"
        }
        initial_pallet_count = Pallet.objects.count()
        initial_event_count = StockEvent.objects.count()

        # Simulate DB constraint collision during Pallet.objects.create
        with patch('warehouse.views.Pallet.objects.create', side_effect=IntegrityError("Simulated concurrent collision")):
            res = self.client.post('/api/pallets/load/', payload, format='json')
            self.assertEqual(res.status_code, 409)
            self.assertEqual(res.json()['error']['code'], 'conflict')

        # Assert no half-written rows exist
        self.assertEqual(Pallet.objects.count(), initial_pallet_count)
        self.assertEqual(StockEvent.objects.count(), initial_event_count)


# ============================================================================
# 4. UNLOAD PALLET TESTS
# ============================================================================

class UnloadPalletTests(APITestCase):
    def setUp(self):
        self.tech = User.objects.create_user(username='tech_unloader', password='pw', role=User.Role.TECHNICIAN)
        self.token, _ = Token.objects.get_or_create(user=self.tech)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

        for col in ['A', 'B', 'C', 'D', 'E']:
            for row in range(1, 6):
                code = f"{col}{row}"
                Location.objects.create(code=code, column=col, row=row, is_transfer_point=(code == 'A1'))

        self.loc_b2 = Location.objects.get(code='B2')
        self.pallet = Pallet.objects.create(
            pallet_number='PLT-UNLOAD-1',
            barcode='BC-UNLOAD-1',
            item_name='Gearbox Assembly',
            quantity=5,
            location=self.loc_b2,
            status=PalletStatus.IN_STOCK,
            loaded_by=self.tech
        )

    def test_unload_success_and_frees_cell_for_reload(self):
        res = self.client.post('/api/locations/B2/unload/')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'removed')
        self.assertIsNotNone(data['unloaded_at'])
        self.assertEqual(data['unloaded_by'], 'tech_unloader')

        # Cell B2 is now free: reloading into B2 succeeds
        reload_payload = {
            "pallet_number": "PLT-RELOAD-NEW",
            "barcode": "BC-RELOAD-NEW",
            "item_name": "New Gearbox",
            "quantity": 10,
            "destination": "B2"
        }
        res_reload = self.client.post('/api/pallets/load/', reload_payload, format='json')
        self.assertEqual(res_reload.status_code, 201)

    def test_unload_empty_cell_returns_409(self):
        res = self.client.post('/api/locations/C3/unload/')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['error']['code'], 'location_empty')

    def test_unload_a1_returns_400(self):
        res = self.client.post('/api/locations/A1/unload/')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['error']['code'], 'invalid_location')

    def test_unload_unknown_location_returns_404(self):
        res = self.client.post('/api/locations/XYZ/unload/')
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.json()['error']['code'], 'location_not_found')

    def test_pallet_kept_as_removed_with_history(self):
        self.client.post('/api/locations/B2/unload/')
        p = Pallet.objects.get(pallet_number='PLT-UNLOAD-1')
        self.assertEqual(p.status, PalletStatus.REMOVED)
        self.assertEqual(p.location, self.loc_b2)  # Location retained for audit history
        self.assertIsNotNone(p.unloaded_at)
        self.assertEqual(p.unloaded_by, self.tech)

        event = StockEvent.objects.filter(pallet=p, event_type=StockEventType.UNLOAD).first()
        self.assertIsNotNone(event)
        self.assertEqual(event.location, self.loc_b2)

    def test_removed_pallet_number_and_barcode_can_be_reused(self):
        # 1. Unload initial pallet
        self.client.post('/api/locations/B2/unload/')

        # 2. Reload with the same pallet_number and barcode at location C1
        reuse_payload = {
            "pallet_number": "PLT-UNLOAD-1",
            "barcode": "BC-UNLOAD-1",
            "item_name": "Reused Pallet",
            "quantity": 15,
            "destination": "C1"
        }
        res = self.client.post('/api/pallets/load/', reuse_payload, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(Pallet.objects.filter(pallet_number='PLT-UNLOAD-1').count(), 2)
        self.assertEqual(Pallet.objects.filter(pallet_number='PLT-UNLOAD-1', status=PalletStatus.IN_STOCK).count(), 1)
        self.assertEqual(Pallet.objects.filter(pallet_number='PLT-UNLOAD-1', status=PalletStatus.REMOVED).count(), 1)


# ============================================================================
# 5. USER ADMINISTRATION TESTS
# ============================================================================

class UserAdministrationTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='main_admin', password='StrongPassword1!', role=User.Role.ADMIN)
        self.token, _ = Token.objects.get_or_create(user=self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def test_create_user_auditor_and_technician(self):
        # Auditor
        res_aud = self.client.post('/api/users/', {
            'username': 'new_auditor',
            'password': 'StrongPassword1!',
            'role': 'auditor'
        }, format='json')
        self.assertEqual(res_aud.status_code, 201)
        self.assertEqual(res_aud.json()['role'], 'auditor')

        # Technician
        res_tech = self.client.post('/api/users/', {
            'username': 'new_tech',
            'password': 'StrongPassword1!',
            'role': 'technician'
        }, format='json')
        self.assertEqual(res_tech.status_code, 201)
        self.assertEqual(res_tech.json()['role'], 'technician')

    def test_create_user_admin_role_rejected(self):
        res = self.client.post('/api/users/', {
            'username': 'bad_admin',
            'password': 'StrongPassword1!',
            'role': 'admin'
        }, format='json')
        self.assertEqual(res.status_code, 400)

    def test_create_user_duplicate_username_rejected(self):
        self.client.post('/api/users/', {
            'username': 'user_dup',
            'password': 'StrongPassword1!',
            'role': 'technician'
        }, format='json')

        res = self.client.post('/api/users/', {
            'username': 'user_dup',
            'password': 'StrongPassword1!',
            'role': 'auditor'
        }, format='json')
        self.assertEqual(res.status_code, 400)

    def test_create_user_weak_password_rejected(self):
        res = self.client.post('/api/users/', {
            'username': 'weak_user',
            'password': '123',
            'role': 'technician'
        }, format='json')
        self.assertEqual(res.status_code, 400)

    def test_patch_user_role(self):
        target = User.objects.create_user(username='patch_me', password='pw', role=User.Role.TECHNICIAN)
        res = self.client.patch(f'/api/users/{target.id}/', {'role': 'auditor'}, format='json')
        self.assertEqual(res.status_code, 200)
        target.refresh_from_db()
        self.assertEqual(target.role, 'auditor')

    def test_set_password_revokes_tokens(self):
        target = User.objects.create_user(username='pass_target', password='OldPassword1!', role=User.Role.TECHNICIAN)
        target_token, _ = Token.objects.get_or_create(user=target)

        res = self.client.post(f'/api/users/{target.id}/set-password/', {'password': 'NewPassword1!'}, format='json')
        self.assertEqual(res.status_code, 200)

        # Target token is deleted
        self.assertFalse(Token.objects.filter(key=target_token.key).exists())

    def test_deactivate_user_revokes_tokens_and_blocks_login(self):
        target = User.objects.create_user(username='deact_target', password='TargetPass1!', role=User.Role.TECHNICIAN)
        target_token, _ = Token.objects.get_or_create(user=target)

        # Deactivate
        res = self.client.delete(f'/api/users/{target.id}/')
        self.assertEqual(res.status_code, 200)
        target.refresh_from_db()
        self.assertFalse(target.is_active)
        self.assertFalse(Token.objects.filter(key=target_token.key).exists())

        # Attempt to login fails
        login_res = self.client.post('/api/auth/login/', {'username': 'deact_target', 'password': 'TargetPass1!'}, format='json')
        self.assertEqual(login_res.status_code, 401)
        self.assertEqual(login_res.json()['error']['code'], 'user_inactive')

    def test_admin_self_demotion_blocked(self):
        res = self.client.patch(f'/api/users/{self.admin.id}/', {'role': 'technician'}, format='json')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['error']['code'], 'self_role_change_blocked')

    def test_admin_self_deactivation_blocked(self):
        res = self.client.delete(f'/api/users/{self.admin.id}/')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['error']['code'], 'self_deactivation_blocked')

    def test_last_active_admin_deactivation_blocked(self):
        # Even if another admin attempts to delete the ONLY active admin
        second_admin = User.objects.create_user(username='admin_two', password='StrongPassword1!', role=User.Role.ADMIN)
        second_token, _ = Token.objects.get_or_create(user=second_admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {second_token.key}')

        # Deactivate first admin
        res1 = self.client.delete(f'/api/users/{self.admin.id}/')
        self.assertEqual(res1.status_code, 200)

        # Now second_admin is the LAST active admin: deleting second_admin fails
        res2 = self.client.delete(f'/api/users/{second_admin.id}/')
        self.assertEqual(res2.status_code, 409)


# ============================================================================
# 6. DASHBOARD & HISTORY BACKFILL TESTS
# ============================================================================

class DashboardAndHistoryBackfillTests(APITestCase):
    def setUp(self):
        self.auditor = User.objects.create_user(username='dash_aud', password='pw', role=User.Role.AUDITOR)
        self.token, _ = Token.objects.get_or_create(user=self.auditor)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

        for col in ['A', 'B', 'C', 'D', 'E']:
            for row in range(1, 6):
                code = f"{col}{row}"
                Location.objects.create(code=code, column=col, row=row, is_transfer_point=(code == 'A1'))

    def test_dashboard_counts_and_history_structure(self):
        # Create a pallet at B2
        loc_b2 = Location.objects.get(code='B2')
        Pallet.objects.create(
            pallet_number='PLT-DASH-1',
            barcode='BC-DASH-1',
            item_name='Sensors',
            quantity=25,
            location=loc_b2,
            status=PalletStatus.IN_STOCK
        )

        res = self.client.get('/api/dashboard/')
        self.assertEqual(res.status_code, 200)
        data = res.json()

        # Check current counts
        self.assertEqual(data['current']['occupied'], 1)
        self.assertEqual(data['current']['free'], 23)
        self.assertEqual(data['current']['total_storage'], 24)

        # Check history has 7 entries, oldest first, each sums to 24
        history = data['history']
        self.assertEqual(len(history), 7)
        for entry in history:
            self.assertEqual(entry['occupied'] + entry['free'], 24)

        # Chronological order
        dates = [datetime.fromisoformat(h['date']).date() for h in history]
        self.assertEqual(dates, sorted(dates))

    def test_dashboard_history_backfill_when_snapshots_missing(self):
        today = timezone.now().date()
        two_days_ago = today - timedelta(days=2)
        end_of_two_days_ago = timezone.make_aware(datetime.combine(two_days_ago, time(23, 59, 59)))

        loc_b2 = Location.objects.get(code='B2')
        loc_b3 = Location.objects.get(code='B3')

        # Pallet 1: loaded 3 days ago, still in stock -> occupied at end of day 2-days-ago
        Pallet.objects.create(
            pallet_number='PLT-HIST-1',
            barcode='BC-HIST-1',
            item_name='Hist Item 1',
            quantity=10,
            location=loc_b2,
            status=PalletStatus.IN_STOCK,
            loaded_at=end_of_two_days_ago - timedelta(hours=10)
        )

        # Pallet 2: loaded 3 days ago, unloaded yesterday -> occupied at end of day 2-days-ago
        Pallet.objects.create(
            pallet_number='PLT-HIST-2',
            barcode='BC-HIST-2',
            item_name='Hist Item 2',
            quantity=20,
            location=loc_b3,
            status=PalletStatus.REMOVED,
            loaded_at=end_of_two_days_ago - timedelta(hours=12),
            unloaded_at=end_of_two_days_ago + timedelta(days=1)
        )

        # No snapshots exist initially
        self.assertFalse(OccupancySnapshot.objects.filter(date=two_days_ago).exists())

        res = self.client.get('/api/dashboard/')
        self.assertEqual(res.status_code, 200)

        # Backfill must have created OccupancySnapshot for two_days_ago with occupied=2, free=22
        snap = OccupancySnapshot.objects.filter(date=two_days_ago).first()
        self.assertIsNotNone(snap)
        self.assertEqual(snap.occupied_count, 2)
        self.assertEqual(snap.free_count, 22)


# ============================================================================
# 7. SEED DEMO & RECORD SNAPSHOT COMMAND TESTS
# ============================================================================

class SeedDemoAndSnapshotCommandTests(TestCase):
    def test_seed_demo_idempotence(self):
        import os
        os.environ['EVAL_ADMIN_USERNAME'] = 'demo_admin'
        os.environ['EVAL_ADMIN_PASSWORD'] = 'test-admin-pw-1234'
        os.environ['EVAL_AUDITOR_USERNAME'] = 'demo_auditor'
        os.environ['EVAL_AUDITOR_PASSWORD'] = 'test-auditor-pw-1234'
        os.environ['EVAL_TECHNICIAN_USERNAME'] = 'demo_technician'
        os.environ['EVAL_TECHNICIAN_PASSWORD'] = 'test-technician-pw-1234'

        # Run 1
        call_command('seed_demo')
        users1 = User.objects.count()
        locs1 = Location.objects.count()
        shuttles1 = Shuttle.objects.count()
        pallets1 = Pallet.objects.count()
        snaps1 = OccupancySnapshot.objects.count()

        self.assertEqual(users1, 3)
        self.assertEqual(locs1, 25)
        self.assertEqual(shuttles1, 1)
        self.assertEqual(pallets1, 5)
        self.assertEqual(snaps1, 7)

        # Run 2
        call_command('seed_demo')
        self.assertEqual(User.objects.count(), users1)
        self.assertEqual(Location.objects.count(), locs1)
        self.assertEqual(Shuttle.objects.count(), shuttles1)
        self.assertEqual(Pallet.objects.count(), pallets1)
        self.assertEqual(OccupancySnapshot.objects.count(), snaps1)

    def test_seed_demo_does_not_resurrect_unloaded_pallet(self):
        import os
        os.environ['EVAL_ADMIN_PASSWORD'] = 'test-admin-pw-1234'
        os.environ['EVAL_AUDITOR_PASSWORD'] = 'test-auditor-pw-1234'
        os.environ['EVAL_TECHNICIAN_PASSWORD'] = 'test-technician-pw-1234'

        call_command('seed_demo')
        p = Pallet.objects.get(pallet_number='PLT-1001')
        p.status = PalletStatus.REMOVED
        p.save()

        # Re-run seed_demo
        call_command('seed_demo')
        p.refresh_from_db()
        # Must not be resurrected to in_stock
        self.assertEqual(p.status, PalletStatus.REMOVED)
        self.assertEqual(Pallet.objects.count(), 5)

    def test_seed_demo_skips_user_when_password_env_missing(self):
        import os
        os.environ.pop('EVAL_ADMIN_PASSWORD', None)
        os.environ['EVAL_AUDITOR_PASSWORD'] = 'test-auditor-pw-1234'
        os.environ['EVAL_TECHNICIAN_PASSWORD'] = 'test-technician-pw-1234'

        call_command('seed_demo')
        self.assertFalse(User.objects.filter(role=User.Role.ADMIN).exists())
        self.assertTrue(User.objects.filter(role=User.Role.AUDITOR).exists())
        self.assertTrue(User.objects.filter(role=User.Role.TECHNICIAN).exists())

    def test_record_snapshot_idempotent(self):
        today = timezone.now().date()
        for col in ['A', 'B', 'C', 'D', 'E']:
            for row in range(1, 6):
                code = f"{col}{row}"
                Location.objects.create(code=code, column=col, row=row, is_transfer_point=(code == 'A1'))

        # Run 1
        call_command('record_snapshot')
        snap = OccupancySnapshot.objects.get(date=today)
        self.assertEqual(snap.occupied_count, 0)
        self.assertEqual(snap.free_count, 24)

        # Run 2
        call_command('record_snapshot')
        self.assertEqual(OccupancySnapshot.objects.filter(date=today).count(), 1)


# ============================================================================
# 8. SECRET KEY & LOCAL EVALUATION SETTINGS TESTS
# ============================================================================

class SecretKeySettingsTests(TestCase):
    def test_secret_key_uses_django_secret_key_when_set(self):
        env = {
            'DJANGO_SECRET_KEY': 'explicit-custom-secret-key-for-testing',
            'DATABASE_URL': 'postgres://user:pass@localhost:5432/wms',
        }
        key = resolve_secret_key(env)
        self.assertEqual(key, 'explicit-custom-secret-key-for-testing')

    def test_secret_key_local_sqlite_fallback_emits_warning(self):
        env = {
            'DJANGO_DEBUG': 'False',
        }
        with self.assertWarns(RuntimeWarning) as cm:
            key = resolve_secret_key(env)
        self.assertEqual(key, LOCAL_EVAL_SECRET_KEY)
        self.assertIn('local', str(cm.warning).lower())

    def test_secret_key_hosted_database_url_without_key_raises(self):
        env = {
            'DJANGO_DEBUG': 'False',
            'DATABASE_URL': 'postgres://user:pass@localhost:5432/wms',
        }
        with self.assertRaises(ImproperlyConfigured):
            resolve_secret_key(env)
