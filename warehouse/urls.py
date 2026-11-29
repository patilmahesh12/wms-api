from django.urls import path
from warehouse.views import (
    LoginView,
    LogoutView,
    MeView,
    WarehouseMapView,
    PalletListView,
    PalletDetailView,
    PalletLoadView,
    LocationUnloadView,
    ShuttleView,
    DashboardView,
    UserListCreateView,
    UserDetailUpdateDeleteView,
    UserSetPasswordView,
)

urlpatterns = [
    # Auth endpoints
    path('auth/login/', LoginView.as_view(), name='auth_login'),
    path('auth/logout/', LogoutView.as_view(), name='auth_logout'),
    path('auth/me/', MeView.as_view(), name='auth_me'),

    # Map endpoint
    path('map/', WarehouseMapView.as_view(), name='warehouse_map'),

    # Pallets endpoints
    path('pallets/', PalletListView.as_view(), name='pallet_list'),
    path('pallets/<int:pk>/', PalletDetailView.as_view(), name='pallet_detail'),
    path('pallets/load/', PalletLoadView.as_view(), name='pallet_load'),

    # Location unload endpoint
    path('locations/<str:code>/unload/', LocationUnloadView.as_view(), name='location_unload'),

    # Shuttle status endpoint
    path('shuttle/', ShuttleView.as_view(), name='shuttle_status'),

    # Auditor dashboard endpoint
    path('dashboard/', DashboardView.as_view(), name='auditor_dashboard'),

    # User management endpoints
    path('users/', UserListCreateView.as_view(), name='user_list_create'),
    path('users/<int:pk>/', UserDetailUpdateDeleteView.as_view(), name='user_detail_update_delete'),
    path('users/<int:pk>/set-password/', UserSetPasswordView.as_view(), name='user_set_password'),
]
