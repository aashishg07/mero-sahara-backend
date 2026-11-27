from rest_framework_dataclasses.serializers import DataclassSerializer

from activity_log.domain.entity.activity_log_entity import ActivityLogEntity


class ActivityLogSerializer(DataclassSerializer):
    class Meta:
        dataclass = ActivityLogEntity
        fields = [
            "id",
            "user_id",
            "user_username",
            "action",
            "message",
            "before_data",
            "current_data",
            "created_at",
        ]
        read_only_fields = fields
