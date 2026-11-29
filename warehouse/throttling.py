from rest_framework.throttling import AnonRateThrottle


class LoginRateThrottle(AnonRateThrottle):
    """
    Limits unauthenticated login attempts per IP to 20/minute.
    """
    scope = 'login'
