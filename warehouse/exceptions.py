import logging
from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    NotAuthenticated,
    AuthenticationFailed,
    PermissionDenied,
    NotFound,
    ValidationError,
    MethodNotAllowed,
    Throttled,
)
from django.http import Http404

logger = logging.getLogger(__name__)


class APIError(Exception):
    """
    Standard application error conforming to the unified error response shape.
    """
    def __init__(self, message, code="error", status_code=400, fields=None):
        self.message = message
        self.code = code
        self.status_code = status_code
        self.fields = fields or {}
        super().__init__(message)


def error_response(message, code="error", status_code=400, fields=None):
    """
    Helper to construct standard error response:
    {"error": {"code": "...", "message": "...", "fields": {...}}}
    """
    return Response(
        {
            "error": {
                "code": code,
                "message": message,
                "fields": fields or {},
            }
        },
        status=status_code
    )


def custom_exception_handler(exc, context):
    """
    Custom exception handler to ensure all error responses have the exact shape:
    {"error": {"code": "...", "message": "...", "fields": {...}}}
    """
    if isinstance(exc, APIError):
        return error_response(
            message=exc.message,
            code=exc.code,
            status_code=exc.status_code,
            fields=exc.fields
        )

    # Call REST framework's default exception handler first to get standard response
    response = exception_handler(exc, context)

    if response is not None:
        status_code = response.status_code
        fields = {}

        if isinstance(exc, (NotAuthenticated, AuthenticationFailed)):
            code = "not_authenticated"
            message = str(response.data.get("detail", "Authentication credentials were not provided."))
        elif isinstance(exc, PermissionDenied):
            code = "permission_denied"
            message = str(response.data.get("detail", "You do not have permission to perform this action."))
        elif isinstance(exc, (NotFound, Http404)):
            code = "not_found"
            message = str(response.data.get("detail", "The requested resource was not found."))
        elif isinstance(exc, Throttled):
            code = "throttled"
            wait = exc.wait or 60
            message = f"Request was throttled. Expected available in {wait} seconds."
        elif isinstance(exc, MethodNotAllowed):
            code = "method_not_allowed"
            message = str(response.data.get("detail", "Method not allowed."))
        elif isinstance(exc, ValidationError):
            code = "validation_error"
            if isinstance(response.data, dict):
                for k, v in response.data.items():
                    if isinstance(v, list):
                        fields[k] = [str(i) for i in v]
                    else:
                        fields[k] = [str(v)]
                message = "Validation failed for one or more fields."
            elif isinstance(response.data, list):
                message = " ".join([str(i) for i in response.data])
            else:
                message = str(response.data)
        else:
            code = "error"
            message = str(response.data.get("detail", "An error occurred."))

        return error_response(
            message=message,
            code=code,
            status_code=status_code,
            fields=fields
        )

    # Unhandled server errors (500)
    logger.error("Unhandled exception in API: %s", exc, exc_info=True)
    return error_response(
        message="An unexpected server error occurred.",
        code="internal_server_error",
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        fields={}
    )
