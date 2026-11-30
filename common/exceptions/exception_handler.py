"""
Centralized exception handler for Django REST Framework
This ensures consistent error responses across all endpoints
"""

import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .exceptions import BaseApplicationException

logger = logging.getLogger(__name__)


def extract_error_message(data):
    """
    Extract error message from DRF exception data.

    Args:
        data: Exception data from DRF

    Returns:
        Error message string
    """
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list) and value:
                return value[0]
            return str(value)
    return "An error occurred"


def custom_exception_handler(exc, context):
    """
    Custom exception handler for consistent error responses.

    Handles:
        - BaseApplicationException: Custom application exceptions
        - Http404: Django 404 errors
        - DjangoValidationError: Django validation errors
        - DRF exceptions: All other REST framework exceptions
        - Unhandled exceptions: Logged and returned as 500

    Args:
        exc: The exception instance
        context: Exception context

    Returns:
        Response with consistent error format
    """
    # Handle custom application exceptions
    if isinstance(exc, BaseApplicationException):
        return Response(exc.to_dict(), status=exc.status_code)

    # Handle Django 404
    if isinstance(exc, Http404):
        return Response({"message": "Resource not found", "code": 404}, status=404)

    # Handle Django validation errors
    if isinstance(exc, DjangoValidationError):
        return Response({"message": "Validation failed", "code": 400}, status=400)

    # Handle DRF exceptions
    response = drf_exception_handler(exc, context)

    if response is not None:
        body = {
            "message": extract_error_message(response.data),
            "code": response.status_code,
        }
        # Field-level detail for form validation (additive: `message`/`code`
        # are unchanged). Lets a client put each error next to its input.
        if response.status_code == 400 and isinstance(response.data, dict):
            body["errors"] = response.data
        return Response(body, status=response.status_code)

    # Handle unhandled exceptions
    logger.exception("Unhandled exception", exc_info=exc)
    return Response(
        {"message": "Internal server error", "code": 500},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
