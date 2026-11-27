"""
Activity Log domain-specific exceptions
"""

from common.exceptions import NotFoundException


class ActivityLogNotFoundException(NotFoundException):
    """Raised when activity log is not found"""

    message = "Activity log not found"
