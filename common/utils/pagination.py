from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

# Pagination constants
DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 100
MIN_PAGE_SIZE = 1


class Paginator:
    """
    Unified Pagination utility class with static methods.

    Usage:
        from common.utils import Paginator

        # Calculate total pages
        total_pages = Paginator.calculate_total_pages(105, 10)

        # Validate page size
        safe_size = Paginator.validate_page_size(200)

        # Extract from request
        page = Paginator.get_page_number(request)
        page_size = Paginator.get_page_size(request)

        # Paginate queryset
        paginated = Paginator.paginate_queryset(queryset, page, page_size)
    """

    @staticmethod
    def calculate_total_pages(total_count: int, page_size: int) -> int:
        """
        Calculate total number of pages using ceiling division.

        Args:
            total_count: Total number of items
            page_size: Number of items per page

        Returns:
            Total number of pages

        Examples:
            >>> Paginator.calculate_total_pages(100, 10)
            10
            >>> Paginator.calculate_total_pages(105, 10)
            11
            >>> Paginator.calculate_total_pages(0, 10)
            0
        """
        if total_count == 0:
            return 0
        return (total_count + page_size - 1) // page_size

    @staticmethod
    def validate_page_size(page_size: int, max_size: int = MAX_PAGE_SIZE) -> int:
        """
        Validate and normalize page size.

        Args:
            page_size: Requested page size
            max_size: Maximum allowed page size

        Returns:
            Validated page size (clamped between MIN_PAGE_SIZE and max_size)

        Examples:
            >>> Paginator.validate_page_size(10)
            10
            >>> Paginator.validate_page_size(200)
            100
            >>> Paginator.validate_page_size(0)
            1
            >>> Paginator.validate_page_size(-5)
            1
        """
        if page_size < MIN_PAGE_SIZE:
            return MIN_PAGE_SIZE
        if page_size > max_size:
            return max_size
        return page_size

    @staticmethod
    def get_page_size(
        request, default: int = DEFAULT_PAGE_SIZE, max_size: int = MAX_PAGE_SIZE
    ) -> int:
        """
        Extract and validate page_size from request query parameters.

        Args:
            request: Django/DRF request object
            default: Default page size if not specified
            max_size: Maximum allowed page size

        Returns:
            Validated page size

        Examples:
            GET /api/users/ -> returns default (10)
            GET /api/users/?page_size=25 -> returns 25
            GET /api/users/?page_size=200 -> returns MAX_PAGE_SIZE (100)
            GET /api/users/?page_size=invalid -> returns default (10)
        """
        try:
            page_size = int(request.query_params.get("page_size", default))
            return Paginator.validate_page_size(page_size, max_size)
        except (ValueError, TypeError):
            return default

    @staticmethod
    def get_page_number(request, default: int = 1) -> int:
        """
        Extract and validate page number from request query parameters.

        Args:
            request: Django/DRF request object
            default: Default page number if not specified

        Returns:
            Validated page number (minimum 1)

        Examples:
            GET /api/users/ -> returns 1
            GET /api/users/?page=5 -> returns 5
            GET /api/users/?page=0 -> returns 1
            GET /api/users/?page=-1 -> returns 1
            GET /api/users/?page=invalid -> returns 1
        """
        try:
            page = int(request.query_params.get("page", default))
            return max(1, page)  # Ensure page is at least 1
        except (ValueError, TypeError):
            return default

    @staticmethod
    def paginate_queryset(queryset, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE) -> dict:
        """
        Apply DB-level pagination to a Django QuerySet and return paginated results.

        This function:
        1. Counts total records (single COUNT query)
        2. Applies LIMIT/OFFSET to queryset (only fetches requested page)
        3. Converts to list of dicts
        4. Calculates pagination metadata
        5. Returns standardized pagination response

        Args:
            queryset: Django QuerySet to paginate
            page: Page number (1-indexed, default: 1)
            page_size: Number of items per page (default: DEFAULT_PAGE_SIZE)

        Returns:
            dict with (matches CustomPagination format):
            - links: Object with 'next' and 'previous' (None when using this utility)
            - total_pages: Total number of pages
            - count: Total number of records
            - current_page: Current page number
            - page_size: Items per page
            - results: List of dicts for current page

        Examples:
            >>> from django.contrib.auth.models import User
            >>> queryset = User.objects.filter(is_active=True)
            >>> paginated = Paginator.paginate_queryset(queryset, page=1, page_size=10)
            >>> paginated.keys()
            dict_keys(['links', 'total_pages', 'count', 'current_page', 'page_size', 'results'])
            >>> paginated['current_page']
            1

        Database Optimization:
            Only executes 2 queries:
            - SELECT COUNT(*) FROM table WHERE ...
            - SELECT * FROM table WHERE ... LIMIT 10 OFFSET 0

            Instead of fetching all records and slicing in Python.
        """
        # Get total count BEFORE pagination (single COUNT query)
        total_count = queryset.count()

        # Apply DB-level pagination (LIMIT/OFFSET)
        offset = (page - 1) * page_size
        paginated_queryset = queryset[offset : offset + page_size]

        # NOW convert to list (only fetches page_size records from DB)
        results = list(paginated_queryset)

        # Calculate total pages
        total_pages = Paginator.calculate_total_pages(total_count, page_size)

        return {
            "links": {
                "next": None,  # URL generation requires request object
                "previous": None,
            },
            "total_pages": total_pages,
            "count": total_count,
            "current_page": page,
            "page_size": page_size,
            "results": results,
        }


class CustomPagination(PageNumberPagination):
    """DRF PageNumberPagination with custom response format."""

    page_size = DEFAULT_PAGE_SIZE
    page_size_query_param = "page_size"
    max_page_size = MAX_PAGE_SIZE

    def get_paginated_response(self, data):
        return Response(
            {
                "links": {
                    "next": self.get_next_link(),
                    "previous": self.get_previous_link(),
                },
                "total_pages": self.page.paginator.num_pages,
                "count": self.page.paginator.count,
                "current_page": self.page.number,
                "page_size": self.get_page_size(self.request),
                "results": data,
            }
        )
