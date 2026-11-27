from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from common.utils import SafeImageField
from user.domain.entity.user_entity import UpdateUserProfileEntity, UserEntity, UserProfileEntity


class UserCreateSerializer(DataclassSerializer):
    class Meta:
        dataclass = UserEntity
        fields = (
            "username",
            "email",
            "password",
            "first_name",
            "last_name",
        )


class UserInviteSerializer(DataclassSerializer):
    """
    Admin invite payload — deliberately has no password field.

    The invitee sets their own via the emailed single-use link, so there is
    nothing for an administrator to choose or to pass along out of band.
    """

    class Meta:
        dataclass = UserEntity
        fields = (
            "username",
            "email",
            "first_name",
            "last_name",
        )


class UserUpdateSerializer(DataclassSerializer):
    """
    Serializer for updating user profile data using UpdateUserProfileEntity.
    Only allows specific fields as requested.
    """

    image = SafeImageField(required=False, allow_null=True)

    class Meta:
        dataclass = UpdateUserProfileEntity
        fields = (
            "first_name",
            "last_name",
            "first_name_ne",
            "last_name_ne",
            "middle_name",
            "middle_name_ne",
            "gender",
            "phone",
            "office_number",
            "address",
            "image",
        )
        extra_kwargs = {
            "first_name": {"required": False},
            "last_name": {"required": False},
            "first_name_ne": {"required": False},
            "last_name_ne": {"required": False},
            "middle_name": {"required": False},
            "middle_name_ne": {"required": False},
            "gender": {"required": False},
            "phone": {"required": False},
            "office_number": {"required": False},
            "address": {"required": False},
        }


class UserProfileSerializer(DataclassSerializer):
    """Serializer for reading user profile data."""

    user_id = serializers.IntegerField(source="user")

    class Meta:
        dataclass = UserProfileEntity
        fields = (
            "user_id",
            "username",
            "email",
            "id",
            "first_name",
            "last_name",
            "first_name_ne",
            "last_name_ne",
            "middle_name",
            "middle_name_ne",
            "gender",
            "phone",
            "office_number",
            "address",
            "image",
            "thumbnail",
        )
        # is_superuser is deliberately absent. This serializer backs the user
        # detail endpoint, which only requires user_can_view — exposing the flag
        # there let any viewer enumerate which accounts are superusers, i.e. map
        # the highest-value targets. The /me action adds it back inline, where
        # it is self-disclosure and part of the documented client contract
        # (see docs/RBAC_CLIENT_CONTRACT.md). The user list never carried it:
        # UserRepo projects that with .values() and omits the column.
