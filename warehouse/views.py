from datetime import datetime, time, timedelta
from django.db import transaction, IntegrityError, models
from django.utils import timezone
from django.contrib.auth import authenticate, get_user_model
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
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
from warehouse.permissions import IsAdmin, IsAuditorOrAdmin, IsTechnicianOrAdmin
from warehouse.exceptions import APIError, error_response
from warehouse.throttling import LoginRateThrottle
from warehouse.serializers import (
    UserSerializer,
    UserCreateSerializer,
    UserUpdateSerializer,
    SetPasswordSerializer,
    ShuttleSerializer,
    PalletDetailSerializer,
    PalletLoadSerializer,
    StockEventSerializer,
)

User = get_user_model()


# ============================================================================
# AUTHENTICATION VIEWS
# ============================================================================

class LoginView(APIView):
    """
    POST /api/auth/login/
    Authenticates user and returns API token and user info.
    Throttled per IP via LoginRateThrottle.
    """
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]

    def post(self, request):
        username = request.data.get('username', '').strip()
        password = request.data.get('password', '')

        if not username or not password:
            raise APIError(
                message="Username and password are required.",
                code="missing_credentials",
                status_code=400,
                fields={
                    k: ["This field is required."]
                    for k in (['username'] if not username else []) + (['password'] if not password else [])
                }
            )

        user = authenticate(request=request, username=username, password=password)
        if user is None:
            # Check if user exists but inactive
            existing_user = User.objects.filter(username__iexact=username).first()
            if existing_user and not existing_user.is_active:
                raise APIError(
                    message="User account is deactivated.",
                    code="user_inactive",
                    status_code=401
                )
            raise APIError(
                message="Invalid username or password.",
                code="invalid_credentials",
                status_code=401
            )

        if not user.is_active:
            raise APIError(
                message="User account is deactivated.",
                code="user_inactive",
                status_code=401
            )

        # Issue token and record login time
        token, _ = Token.objects.get_or_create(user=user)
        user.last_login = timezone.now()
        user.save(update_fields=['last_login'])

        return Response({
            "token": token.key,
            "user": {
                "id": user.id,
                "username": user.username,
                "role": user.role,
            }
        }, status=status.HTTP_200_OK)


class LogoutView(APIView):
    """
    POST /api/auth/logout/
    Revokes the current authentication token.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response({"message": "Successfully logged out."}, status=status.HTTP_200_OK)


class MeView(APIView):
    """
    GET /api/auth/me/
    Returns current authenticated user details.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            "id": request.user.id,
            "username": request.user.username,
            "role": request.user.role,
        }, status=status.HTTP_200_OK)


# ============================================================================
# WAREHOUSE MAP VIEW
# ============================================================================

class WarehouseMapView(APIView):
    """
    GET /api/map/
    Returns all 25 locations with occupation status and pallet summary.
    Also returns {occupied, free, total_storage} counts.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        locations = Location.objects.all().order_by('row', 'column').prefetch_related(
            'pallets'
        )

        location_list = []
        occupied_storage_count = 0

        for loc in locations:
            in_stock_pallet = loc.pallets.filter(status=PalletStatus.IN_STOCK).first()
            is_occupied = in_stock_pallet is not None
            pallet_summary = None

            if is_occupied:
                if not loc.is_transfer_point:
                    occupied_storage_count += 1
                pallet_summary = {
                    "id": in_stock_pallet.id,
                    "pallet_number": in_stock_pallet.pallet_number,
                    "item_name": in_stock_pallet.item_name,
                    "quantity": in_stock_pallet.quantity,
                }

            location_list.append({
                "code": loc.code,
                "column": loc.column,
                "row": loc.row,
                "is_transfer_point": loc.is_transfer_point,
                "occupied": is_occupied,
                "pallet": pallet_summary,
            })

        total_storage = 24
        free_storage_count = total_storage - occupied_storage_count

        return Response({
            "locations": location_list,
            "counts": {
                "occupied": occupied_storage_count,
                "free": free_storage_count,
                "total_storage": total_storage,
            }
        }, status=status.HTTP_200_OK)


# ============================================================================
# PALLETS VIEWS
# ============================================================================

class PalletListView(APIView):
    """
    GET /api/pallets/
    List pallets. Supports ?status=in_stock (default), removed, or all.
    Bounded with ?limit= (default 100, max 200) and ?offset=.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        status_param = request.query_params.get('status', 'in_stock').lower()
        queryset = Pallet.objects.select_related('location', 'loaded_by', 'unloaded_by')

        if status_param == 'removed':
            queryset = queryset.filter(status=PalletStatus.REMOVED)
        elif status_param == 'all':
            pass
        else:
            queryset = queryset.filter(status=PalletStatus.IN_STOCK)

        # Sensible bounds/pagination
        limit_param = request.query_params.get('limit')
        offset_param = request.query_params.get('offset', '0')
        try:
            limit = min(int(limit_param), 200) if limit_param else 100
        except (ValueError, TypeError):
            limit = 100
        try:
            offset = max(int(offset_param), 0)
        except (ValueError, TypeError):
            offset = 0

        queryset = queryset[offset:offset + limit]
        serializer = PalletDetailSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class PalletDetailView(APIView):
    """
    GET /api/pallets/<id>/
    Returns full details for a single pallet.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        pallet = Pallet.objects.filter(pk=pk).select_related('location', 'loaded_by', 'unloaded_by').first()
        if not pallet:
            raise APIError("Pallet not found.", code="not_found", status_code=404)
        serializer = PalletDetailSerializer(pallet)
        return Response(serializer.data, status=status.HTTP_200_OK)


class PalletLoadView(APIView):
    """
    POST /api/pallets/load/
    Load a pallet into a free storage location (technician or admin only).
    """
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        serializer = PalletLoadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        pallet_number = data['pallet_number']
        barcode = data['barcode']
        item_name = data['item_name']
        quantity = data['quantity']
        dest_code = data['destination']

        try:
            with transaction.atomic():
                # Lock the location row for concurrency safety
                location = Location.objects.select_for_update().filter(code=dest_code).first()
                if not location:
                    raise APIError(
                        f"Destination location '{dest_code}' does not exist.",
                        code="location_not_found",
                        status_code=404
                    )

                if location.is_transfer_point:
                    raise APIError(
                        "Cannot load pallet into transfer point A1. Pallets can only be loaded into storage locations (B1-E5, A2-A5).",
                        code="invalid_destination",
                        status_code=400,
                        fields={"destination": "Transfer point A1 cannot be used for storage."}
                    )

                # Check if cell is occupied
                if Pallet.objects.filter(location=location, status=PalletStatus.IN_STOCK).exists():
                    raise APIError(
                        f"Location {dest_code} is already occupied.",
                        code="location_occupied",
                        status_code=409,
                        fields={"destination": f"Location {dest_code} is already occupied."}
                    )

                # Check duplicate pallet_number among in_stock pallets
                if Pallet.objects.filter(pallet_number=pallet_number, status=PalletStatus.IN_STOCK).exists():
                    raise APIError(
                        f"Pallet number '{pallet_number}' is already in stock.",
                        code="duplicate_pallet_number",
                        status_code=409,
                        fields={"pallet_number": f"Pallet number '{pallet_number}' is already in stock."}
                    )

                # Check duplicate barcode among in_stock pallets
                if Pallet.objects.filter(barcode=barcode, status=PalletStatus.IN_STOCK).exists():
                    raise APIError(
                        f"Barcode '{barcode}' is already in stock.",
                        code="duplicate_barcode",
                        status_code=409,
                        fields={"barcode": f"Barcode '{barcode}' is already in stock."}
                    )

                now = timezone.now()
                pallet = Pallet.objects.create(
                    pallet_number=pallet_number,
                    barcode=barcode,
                    item_name=item_name,
                    quantity=quantity,
                    location=location,
                    status=PalletStatus.IN_STOCK,
                    loaded_by=request.user,
                    loaded_at=now,
                )

                StockEvent.objects.create(
                    pallet=pallet,
                    event_type=StockEventType.LOAD,
                    location=location,
                    performed_by=request.user,
                    timestamp=now,
                )

        except IntegrityError:
            raise APIError(
                "Conflict occurred while loading pallet: destination location or pallet details conflict with another in-stock pallet.",
                code="conflict",
                status_code=409
            )

        return Response(PalletDetailSerializer(pallet).data, status=status.HTTP_201_CREATED)


class LocationUnloadView(APIView):
    """
    POST /api/locations/<code>/unload/
    Unload pallet from storage location, returning it to A1 and removing from stock.
    Technician or admin only.
    """
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request, code):
        loc_code = code.strip().upper()

        try:
            with transaction.atomic():
                location = Location.objects.select_for_update().filter(code=loc_code).first()
                if not location:
                    raise APIError(
                        f"Location '{loc_code}' does not exist.",
                        code="location_not_found",
                        status_code=404
                    )

                if location.is_transfer_point:
                    raise APIError(
                        "Cannot unload transfer point A1.",
                        code="invalid_location",
                        status_code=400
                    )

                pallet = Pallet.objects.select_for_update().filter(
                    location=location,
                    status=PalletStatus.IN_STOCK
                ).first()

                if not pallet:
                    raise APIError(
                        f"Location {loc_code} is already empty.",
                        code="location_empty",
                        status_code=409
                    )

                now = timezone.now()
                pallet.status = PalletStatus.REMOVED
                pallet.unloaded_at = now
                pallet.unloaded_by = request.user
                # Location stays recorded for audit history
                pallet.save(update_fields=['status', 'unloaded_at', 'unloaded_by'])

                StockEvent.objects.create(
                    pallet=pallet,
                    event_type=StockEventType.UNLOAD,
                    location=location,
                    performed_by=request.user,
                    timestamp=now,
                )

        except IntegrityError:
            raise APIError(
                "Conflict occurred while unloading pallet.",
                code="conflict",
                status_code=409
            )

        return Response(PalletDetailSerializer(pallet).data, status=status.HTTP_200_OK)


# ============================================================================
# SHUTTLE STATUS VIEW
# ============================================================================

class ShuttleView(APIView):
    """
    GET /api/shuttle/
    Returns shuttle identifier, status, and battery percentage.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        shuttle = Shuttle.objects.first()
        if not shuttle:
            shuttle = Shuttle.objects.create(
                identifier='SHUTTLE-01',
                status=ShuttleStatus.IDLE,
                battery_percent=100
            )
        return Response(ShuttleSerializer(shuttle).data, status=status.HTTP_200_OK)


# ============================================================================
# AUDITOR DASHBOARD VIEW
# ============================================================================

class DashboardView(APIView):
    """
    GET /api/dashboard/
    Returns current occupancy counts, 7-day occupancy history (6 historical days + today LIVE),
    in-stock pallet list, total units, oldest pallet age, and 10 most recent StockEvents.
    Auditor and Admin only.
    """
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        total_storage = 24
        # Storage locations currently occupied by in-stock pallets (A1 excluded)
        occupied_storage = Location.objects.filter(
            is_transfer_point=False,
            pallets__status=PalletStatus.IN_STOCK
        ).distinct().count()
        free_storage = total_storage - occupied_storage
        occupancy_percent = round((occupied_storage / total_storage) * 100, 1)

        # 7-day occupancy history: 6 previous calendar days from OccupancySnapshot + today computed LIVE
        # For any past day without snapshot, backfill from Pallet history and persist via update_or_create.
        # Uses localdate() in the configured timezone (Asia/Kolkata).
        today = timezone.localdate()
        history = []
        for days_ago in range(6, 0, -1):
            target_date = today - timedelta(days=days_ago)
            snap = OccupancySnapshot.objects.filter(date=target_date).first()
            if snap:
                occupied = snap.occupied_count
                free = snap.free_count
            else:
                # Backfill from Pallet history:
                # Pallet occupied at end of day D if loaded_at <= end of D and (unloaded_at is null or unloaded_at > end of D)
                end_of_day = timezone.make_aware(
                    datetime.combine(target_date, time(23, 59, 59, 999999)),
                    timezone.get_current_timezone()
                )
                occupied = Pallet.objects.filter(
                    location__isnull=False,
                    location__is_transfer_point=False,
                    loaded_at__lte=end_of_day
                ).filter(
                    models.Q(unloaded_at__isnull=True) | models.Q(unloaded_at__gt=end_of_day)
                ).values('location').distinct().count()

                free = total_storage - occupied
                # Persist so it is computed only once
                snap, _ = OccupancySnapshot.objects.update_or_create(
                    date=target_date,
                    defaults={
                        'occupied_count': occupied,
                        'free_count': free,
                    }
                )

            # Ensure invariant occupied + free == 24
            history.append({
                "date": target_date.isoformat(),
                "occupied": occupied,
                "free": free,
            })

        # Append today computed live
        history.append({
            "date": today.isoformat(),
            "occupied": occupied_storage,
            "free": free_storage,
        })

        # Pallet details for inspection (bounded)
        in_stock_pallets = Pallet.objects.filter(
            status=PalletStatus.IN_STOCK
        ).select_related('location', 'loaded_by').order_by('loaded_at')

        pallet_list = []
        total_units = 0
        oldest_pallet_age_seconds = None
        now = timezone.now()

        for p in in_stock_pallets:
            total_units += p.quantity
            age_sec = int((now - p.loaded_at).total_seconds())
            if oldest_pallet_age_seconds is None or age_sec > oldest_pallet_age_seconds:
                oldest_pallet_age_seconds = age_sec

            if len(pallet_list) < 100:  # Bounded to 100 entries
                pallet_list.append({
                    "id": p.id,
                    "code": p.location.code if p.location else None,
                    "pallet_number": p.pallet_number,
                    "item_name": p.item_name,
                    "quantity": p.quantity,
                    "loaded_at": p.loaded_at.isoformat(),
                })

        # 10 most recent StockEvents
        recent_events = StockEvent.objects.select_related(
            'pallet', 'location', 'performed_by'
        ).order_by('-timestamp')[:10]

        return Response({
            "current": {
                "occupied": occupied_storage,
                "free": free_storage,
                "total_storage": total_storage,
                "occupancy_percent": occupancy_percent,
            },
            "history": history,
            "pallets": pallet_list,
            "total_units": total_units,
            "oldest_pallet_age_seconds": oldest_pallet_age_seconds,
            "recent_events": StockEventSerializer(recent_events, many=True).data,
        }, status=status.HTTP_200_OK)


# ============================================================================
# USER ADMINISTRATION VIEWS (Admin only)
# ============================================================================

class UserListCreateView(APIView):
    """
    GET /api/users/ - list all users.
    POST /api/users/ - create user (auditor or technician only).
    Admin only.
    """
    permission_classes = [IsAdmin]

    def get(self, request):
        users = User.objects.all().order_by('id')
        return Response(UserSerializer(users, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = User.objects.create_user(
            username=data['username'],
            password=data['password'],
            role=data['role'],
        )
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailUpdateDeleteView(APIView):
    """
    PATCH /api/users/<id>/ - update role or is_active.
    DELETE /api/users/<id>/ - deactivate user (is_active=False) and revoke tokens.
    Admin only.
    """
    permission_classes = [IsAdmin]

    def get_object(self, pk):
        user = User.objects.filter(pk=pk).first()
        if not user:
            raise APIError("User not found.", code="not_found", status_code=404)
        return user

    def patch(self, request, pk):
        target_user = self.get_object(pk)
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if 'role' in data:
            new_role = data['role']
            if target_user.id == request.user.id and new_role != target_user.role:
                raise APIError(
                    "Admins cannot change their own role.",
                    code="self_role_change_blocked",
                    status_code=409
                )
            if target_user.role == User.Role.ADMIN and new_role != User.Role.ADMIN:
                # Check last active admin
                remaining_admins = User.objects.filter(role=User.Role.ADMIN, is_active=True).exclude(id=target_user.id).count()
                if remaining_admins == 0:
                    raise APIError(
                        "Cannot change role of the last active admin.",
                        code="last_admin_removal_blocked",
                        status_code=409
                    )
            target_user.role = new_role

        if 'is_active' in data:
            new_active = data['is_active']
            if not new_active:
                if target_user.id == request.user.id:
                    raise APIError(
                        "Admins cannot deactivate their own account.",
                        code="self_deactivation_blocked",
                        status_code=409
                    )
                if target_user.role == User.Role.ADMIN and target_user.is_active:
                    remaining_admins = User.objects.filter(role=User.Role.ADMIN, is_active=True).exclude(id=target_user.id).count()
                    if remaining_admins == 0:
                        raise APIError(
                            "Cannot deactivate the last active admin.",
                            code="last_admin_removal_blocked",
                            status_code=409
                        )
                # Deactivating revokes tokens
                Token.objects.filter(user=target_user).delete()
            target_user.is_active = new_active

        target_user.save()
        return Response(UserSerializer(target_user).data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        target_user = self.get_object(pk)

        if target_user.id == request.user.id:
            raise APIError(
                "Admins cannot deactivate their own account.",
                code="self_deactivation_blocked",
                status_code=409
            )

        if target_user.role == User.Role.ADMIN and target_user.is_active:
            remaining_admins = User.objects.filter(role=User.Role.ADMIN, is_active=True).exclude(id=target_user.id).count()
            if remaining_admins == 0:
                raise APIError(
                    "Cannot deactivate the last active admin.",
                    code="last_admin_removal_blocked",
                    status_code=409
                )

        target_user.is_active = False
        target_user.save(update_fields=['is_active'])
        Token.objects.filter(user=target_user).delete()

        return Response({
            "message": f"User '{target_user.username}' deactivated and tokens revoked."
        }, status=status.HTTP_200_OK)


class UserSetPasswordView(APIView):
    """
    POST /api/users/<id>/set-password/
    Sets a new password for target user and revokes their active tokens.
    Admin only.
    """
    permission_classes = [IsAdmin]

    def post(self, request, pk):
        user = User.objects.filter(pk=pk).first()
        if not user:
            raise APIError("User not found.", code="not_found", status_code=404)

        serializer = SetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user.set_password(serializer.validated_data['password'])
        user.save()
        Token.objects.filter(user=user).delete()

        return Response({
            "message": f"Password updated for user '{user.username}'. All active sessions revoked."
        }, status=status.HTTP_200_OK)
