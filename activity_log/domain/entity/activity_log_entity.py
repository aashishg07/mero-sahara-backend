from dataclasses import dataclass
from datetime import datetime
from typing import Any

from common.exceptions import ValidationException


@dataclass
class ActivityLogEntity:
    action: str
    message: str = ""
    user_id: int | None = None
    user_username: str = ""
    before_data: dict[str, Any] | None = None
    current_data: dict[str, Any] | None = None
    id: int | None = None
    created_at: datetime | None = None

    def __post_init__(self):
        self.validate()

    def validate(self):
        if not self.action or not self.action.strip():
            raise ValidationException("Activity action cannot be empty")

        if len(self.action) > 100:
            raise ValidationException("Activity action cannot be longer than 100 characters")
