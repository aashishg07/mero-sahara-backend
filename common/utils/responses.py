"""
Unified API Response Helpers

Provides standardized response class for consistent API responses across the system.
All responses follow REST conventions with appropriate HTTP status codes.
"""

from typing import Any

from rest_framework import status
from rest_framework.response import Response


class APIResponse:
    """
    Unified API Response class with static methods for consistent responses.

    Usage:
        from common.utils import APIResponse

        # Success responses
        return APIResponse.success(data)
        return APIResponse.retrieve(user_data)
        return APIResponse.list(users)
        return APIResponse.created(user_data, message="User created")
        return APIResponse.updated(user_data, message="User updated")
        return APIResponse.deleted()
        return APIResponse.deleted("User deleted successfully")

        # Error responses
        return APIResponse.error("Error occurred", status_code=400)
        return APIResponse.bad_request("Invalid input")
        return APIResponse.not_found("User not found")
        return APIResponse.unauthorized("Login required")
        return APIResponse.forbidden("Access denied")
        return APIResponse.conflict("Username already exists")
    """

    @staticmethod
    def success(
        data: Any = None,
        message: str | None = None,
        status_code: int = status.HTTP_200_OK,
        **kwargs,
    ) -> Response:
        """
        Generic success response.

        Args:
            data: Response data (dict, list, or any serializable object)
            message: Optional success message
            status_code: HTTP status code (default: 200)
            **kwargs: Additional fields to include in response

        Returns:
            DRF Response object

        Examples:
            >>> APIResponse.success({"user_id": 123})
            Response({"user_id": 123}, status=200)

            >>> APIResponse.success({"user_id": 123}, message="User retrieved")
            Response({"user_id": 123, "message": "User retrieved"}, status=200)
        """
        if message:
            kwargs["message"] = message

        if data is not None:
            if isinstance(data, dict) and kwargs:
                response_data = {**data, **kwargs}
            else:
                response_data = data
                if kwargs:
                    # If data is not a dict but we have extra kwargs, wrap it
                    response_data = {"data": data, **kwargs}
        else:
            response_data = kwargs if kwargs else None

        return Response(response_data, status=status_code)

    @staticmethod
    def retrieve(data: dict[str, Any], message: str | None = None) -> Response:
        """
        Retrieve/GET single resource response (200 OK).

        Args:
            data: Resource data
            message: Optional message

        Returns:
            Response with 200 OK

        Example:
            >>> APIResponse.retrieve({"id": 1, "username": "john"})
            Response({"id": 1, "username": "john"}, status=200)
        """
        return APIResponse.success(data, message, status.HTTP_200_OK)

    @staticmethod
    def list(data: Any, message: str | None = None) -> Response:
        """
        List/GET collection response (200 OK).

        Args:
            data: List of resources or paginated response dict
            message: Optional message

        Returns:
            Response with 200 OK

        Examples:
            >>> APIResponse.list([{"id": 1}, {"id": 2}])
            Response([{"id": 1}, {"id": 2}], status=200)

            >>> APIResponse.list({"results": [...], "count": 10, ...})
            Response({...}, status=200)
        """
        return APIResponse.success(data, message, status.HTTP_200_OK)

    @staticmethod
    def created(
        data: dict[str, Any], message: str | None = None, location: str | None = None
    ) -> Response:
        """
        Create/POST success response (201 CREATED).

        Args:
            data: Created resource data
            message: Optional success message (e.g., "User created successfully")
            location: Optional Location header value (resource URL)

        Returns:
            Response with 201 CREATED

        Examples:
            >>> APIResponse.created({"id": 123, "username": "john"})
            Response({"id": 123, "username": "john"}, status=201)

            >>> APIResponse.created(user_data, message="User created successfully")
            Response({..., "message": "User created successfully"}, status=201)

            >>> APIResponse.created(user_data, location="/api/users/123/")
            Response with Location header set
        """
        response = APIResponse.success(data, message, status.HTTP_201_CREATED)
        if location:
            response["Location"] = location
        return response

    @staticmethod
    def updated(data: dict[str, Any] | None = None, message: str | None = None) -> Response:
        """
        Update/PUT/PATCH success response (200 OK).

        Args:
            data: Updated resource data (optional)
            message: Optional success message (e.g., "User updated successfully")

        Returns:
            Response with 200 OK

        Examples:
            >>> APIResponse.updated({"id": 123, "username": "john_updated"})
            Response({"id": 123, "username": "john_updated"}, status=200)

            >>> APIResponse.updated(message="User updated successfully")
            Response({"message": "User updated successfully"}, status=200)
        """
        if data is None and message:
            data = {}
        return APIResponse.success(data, message, status.HTTP_200_OK)

    @staticmethod
    def deleted(message: str | None = None) -> Response:
        """
        Delete/DELETE success response (204 NO CONTENT or 200 OK with message).

        Args:
            message: Optional success message

        Returns:
            Response with 204 NO CONTENT (if no message) or 200 OK (if message provided)

        Examples:
            >>> APIResponse.deleted()
            Response(status=204)

            >>> APIResponse.deleted("User deleted successfully")
            Response({"message": "User deleted successfully"}, status=200)
        """
        if message:
            return APIResponse.success(None, message, status.HTTP_200_OK)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @staticmethod
    def no_content() -> Response:
        """
        Success with no content (204 NO CONTENT).

        Returns:
            Empty response with 204 NO CONTENT

        Example:
            >>> APIResponse.no_content()
            Response(status=204)
        """
        return Response(status=status.HTTP_204_NO_CONTENT)

    @staticmethod
    def accepted(data: dict[str, Any] | None = None, message: str | None = None) -> Response:
        """
        Accepted for processing response (202 ACCEPTED).

        Used for async operations where processing hasn't completed yet.

        Args:
            data: Optional data (e.g., task ID, status URL)
            message: Optional message

        Returns:
            Response with 202 ACCEPTED

        Example:
            >>> APIResponse.accepted({"task_id": "abc123"}, message="Processing started")
            Response({"task_id": "abc123", "message": "Processing started"}, status=202)
        """
        return APIResponse.success(data, message, status.HTTP_202_ACCEPTED)

    @staticmethod
    def error(
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        errors: dict[str, Any] | None = None,
        **kwargs,
    ) -> Response:
        """
        Generic error response.

        Args:
            message: Error message
            status_code: HTTP status code (default: 400)
            errors: Optional detailed error dict
            **kwargs: Additional error fields

        Returns:
            Response with error status code

        Examples:
            >>> APIResponse.error("User not found", status_code=404)
            Response({"message": "User not found"}, status=404)

            >>> APIResponse.error("Validation failed", errors={"email": ["Invalid format"]})
            Response({"message": "Validation failed", "errors": {...}}, status=400)
        """
        response_data = {"message": message}
        if errors:
            response_data["errors"] = errors
        if kwargs:
            response_data.update(kwargs)

        return Response(response_data, status=status_code)

    @staticmethod
    def bad_request(message: str, errors: dict[str, Any] | None = None) -> Response:
        """
        Bad request error (400 BAD REQUEST).

        Args:
            message: Error message
            errors: Optional validation errors

        Returns:
            Response with 400 BAD REQUEST

        Example:
            >>> APIResponse.bad_request("Invalid input", errors={"email": ["Required"]})
            Response({"message": "Invalid input", "errors": {...}}, status=400)
        """
        return APIResponse.error(message, status.HTTP_400_BAD_REQUEST, errors)

    @staticmethod
    def not_found(message: str = "Resource not found") -> Response:
        """
        Not found error (404 NOT FOUND).

        Args:
            message: Error message (default: "Resource not found")

        Returns:
            Response with 404 NOT FOUND

        Example:
            >>> APIResponse.not_found("User not found")
            Response({"message": "User not found"}, status=404)
        """
        return APIResponse.error(message, status.HTTP_404_NOT_FOUND)

    @staticmethod
    def unauthorized(message: str = "Authentication required") -> Response:
        """
        Unauthorized error (401 UNAUTHORIZED).

        Args:
            message: Error message (default: "Authentication required")

        Returns:
            Response with 401 UNAUTHORIZED

        Example:
            >>> APIResponse.unauthorized("Invalid credentials")
            Response({"message": "Invalid credentials"}, status=401)
        """
        return APIResponse.error(message, status.HTTP_401_UNAUTHORIZED)

    @staticmethod
    def forbidden(message: str = "Permission denied") -> Response:
        """
        Forbidden error (403 FORBIDDEN).

        Args:
            message: Error message (default: "Permission denied")

        Returns:
            Response with 403 FORBIDDEN

        Example:
            >>> APIResponse.forbidden("Admin access required")
            Response({"message": "Admin access required"}, status=403)
        """
        return APIResponse.error(message, status.HTTP_403_FORBIDDEN)

    @staticmethod
    def conflict(message: str, errors: dict[str, Any] | None = None) -> Response:
        """
        Conflict error (409 CONFLICT).

        Args:
            message: Error message
            errors: Optional detailed errors

        Returns:
            Response with 409 CONFLICT

        Example:
            >>> APIResponse.conflict("Username already exists")
            Response({"message": "Username already exists"}, status=409)
        """
        return APIResponse.error(message, status.HTTP_409_CONFLICT, errors)

    @staticmethod
    def internal_error(message: str = "Internal server error") -> Response:
        """
        Internal server error (500 INTERNAL SERVER ERROR).

        Args:
            message: Error message (default: "Internal server error")

        Returns:
            Response with 500 INTERNAL SERVER ERROR

        Example:
            >>> APIResponse.internal_error("Database connection failed")
            Response({"message": "Database connection failed"}, status=500)
        """
        return APIResponse.error(message, status.HTTP_500_INTERNAL_SERVER_ERROR)
