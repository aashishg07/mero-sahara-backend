"""
Django ORM implementation of UserRepositoryPort.
This is the infrastructure layer - Django is allowed here!
"""

import dataclasses
from typing import Any

from django.contrib.auth.models import User
from django.contrib.postgres.search import TrigramSimilarity
from django.db import transaction
from django.db.models import Count, F, Q, Value
from django.db.models.functions import Coalesce, Concat, NullIf, Trim

from common.utils import DEFAULT_PAGE_SIZE, Paginator
from common.utils.lookup import lookup_page
from user.domain.entity.user_entity import UpdateUserProfileEntity, UserEntity, UserProfileEntity
from user.domain.error.errors import UserProfileNotFoundException
from user.domain.ports.user_port import UserRepositoryPort
from user.models import UserProfile, UserRole
from user.tasks.images import process_profile_image


class UserRepo(UserRepositoryPort):
    """
    Django ORM implementation of UserRepositoryPort.

    Converts between Domain Entities and Django Models.
    This is where framework-specific code lives.
    """

    def _to_entity(self, user: User) -> UserEntity:
        """
        Convert Django User model to UserEntity.

        Args:
            user: Django User instance

        Returns:
            UserEntity
        """
        return UserEntity(
            id=user.pk,
            username=user.username,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
            is_active=user.is_active,
            password=None,  # Never expose password
        )

    def _to_profile_entity(self, user: UserProfile) -> UserProfileEntity:
        """
        Convert Django UserProfile model to UserProfileEntity.

        Args:
            user: Django User instance

        Returns:
            UserEntity
        """
        return UserProfileEntity(
            id=user.pk,
            user=user.user.pk,
            username=user.username,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
            first_name_ne=user.first_name_ne,
            last_name_ne=user.last_name_ne,
            middle_name=user.middle_name,
            middle_name_ne=user.middle_name_ne,
            gender=user.gender,
            phone=user.phone,
            office_number=user.office_number,
            address=user.address,
            image=user.image.url if user.image else None,
            thumbnail=user.thumbnail.url if user.thumbnail else None,
            is_superuser=user.user.is_superuser,
        )

    def _attach_profile_file_urls(self, paginated_data: dict) -> dict:
        for row in paginated_data["results"]:
            if row.get("image"):
                row["image"] = UserProfile._meta.get_field("image").storage.url(row["image"])
            if row.get("thumbnail"):
                row["thumbnail"] = UserProfile._meta.get_field("thumbnail").storage.url(
                    row["thumbnail"]
                )
        return paginated_data

    def find_by_email(self, email: str) -> UserEntity | None:
        """
        Find user by email address.

        Args:
            email: Email to search for

        Returns:
            UserEntity if found, None otherwise
        """
        try:
            user = User.objects.get(email__iexact=email)
            return self._to_entity(user)
        except User.DoesNotExist:
            return None

    def find_by_username(self, username: str) -> UserEntity | None:
        """
        Find user by username.

        Args:
            username: Username to search for

        Returns:
            UserEntity if found, None otherwise
        """
        try:
            user = User.objects.get(username=username)
            return self._to_entity(user)
        except User.DoesNotExist:
            return None

    @transaction.atomic
    def create_user(self, entity: UserEntity) -> UserEntity:
        """
        Create a new user in database.

        Note: Uniqueness checks happen in use case layer,
        so we just create the user here.

        Args:
            entity: UserEntity with user data

        Returns:
            UserEntity with ID populated
        """
        user = User.objects.create_user(
            username=entity.username,
            email=entity.email,
            password=entity.password,
            is_active=entity.is_active,
            first_name=entity.first_name or "",
            last_name=entity.last_name or "",
        )

        # Profile creation is explicit (was a post_save signal). Same atomic
        # block, so a user can never exist without its profile.
        UserProfile.objects.create(
            user=user,
            username=user.username,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
        )

        # Return as entity with ID
        return self._to_entity(user)

    @transaction.atomic
    def save_profile_image(self, user_id: int, image_file: Any) -> UserProfileEntity | None:
        """
        Save an uploaded image to the user's profile.

        The UserProfile record is created alongside the User in create_user().

        EXIF stripping and thumbnail generation are dispatched to Celery rather
        than run inline — they are slow PIL operations and must not block the
        upload response. Dispatch happens after commit so the worker cannot read
        a row this transaction has not written yet.
        """
        profile = self._ensure_profile(user_id)
        if profile is None:
            return None

        profile.image = image_file
        # Clear any stale thumbnail so the task treats this as unprocessed.
        profile.thumbnail = None
        profile.save(update_fields=["image", "thumbnail", "updated_at"])

        transaction.on_commit(lambda: process_profile_image.delay(profile.pk))

        return self._to_profile_entity(profile)

    # Trigram similarity threshold for the fuzzy tier. Applies to the *sum* of
    # three per-field scores, not a single one. These are single-token identity
    # fields (username, email, first_name), where whole-value TrigramSimilarity
    # is the right comparison. For a multi-word field — an organisation name, an
    # address — whole-value similarity scores real matches near zero and you
    # want TrigramWordSimilarity instead; see rules/performance.md.
    _SEARCH_SIMILARITY_THRESHOLD = 0.6
    _SEARCH_FUZZY_MIN_LENGTH = 3

    @classmethod
    def _apply_search(cls, queryset, search: str):
        """Three-tier search: exact id, short substring, fuzzy trigram.

        Extracted so get_user_list and get_deleted_users cannot drift apart —
        they carried byte-identical copies of this block.
        """
        if search.isdigit():
            return queryset.filter(user__id=int(search))

        if len(search) < cls._SEARCH_FUZZY_MIN_LENGTH:
            # Trigram indexes need 3 characters to be useful, so short queries
            # fall back to a plain substring match.
            return queryset.filter(
                Q(username__icontains=search)
                | Q(email__icontains=search)
                | Q(first_name__icontains=search)
            )

        return (
            queryset.annotate(
                similarity=(
                    TrigramSimilarity("username", search)
                    + TrigramSimilarity("email", search)
                    + TrigramSimilarity("first_name", search)
                )
            )
            .filter(similarity__gt=cls._SEARCH_SIMILARITY_THRESHOLD)
            .order_by("-similarity")
        )

    # Column projection shared by get_user_list and get_deleted_users. Both must
    # project to dicts: _attach_profile_file_urls resolves storage paths by key,
    # and Paginator hands the rows straight into the JSON response, where model
    # instances are not serializable. Kept in one place for the same reason
    # _apply_search was extracted — the two methods drifted once already.
    _LIST_VALUES = (
        "user_id",
        "email",
        "username",
        "first_name",
        "last_name",
        "phone",
        "gender",
        "thumbnail",
        "is_deleted",
    )

    @classmethod
    def _profile_list_values(cls, queryset):
        """Project an ordered UserProfile queryset to the shared list columns."""
        return queryset.values(*cls._LIST_VALUES, is_active=F("user__is_active")).annotate(
            role_count=Count("user__user_role", distinct=True)
        )

    def get_user_list(
        self,
        search: str | None = None,
        page: int = 1,
        page_size: int = DEFAULT_PAGE_SIZE,
        include_deleted: bool = False,
    ) -> dict:
        """
        Get paginated list of user data with table fields (user_id, email, username, first_name, last_name, phone, gender, thumbnail, role_count, is_active, is_deleted).

        Uses optimized search:
        - Numeric: Exact user_id match
        - Short (1-2 chars): Case-insensitive contains
        - Long (3+ chars): PostgreSQL trigram similarity

        Args:
            search: Optional search term
            page: Page number (1-indexed)
            page_size: Number of items per page
            include_deleted: When True, includes soft-deleted profiles too
                (admin console only — see UserViewSet.user_list's permission gate)

        Returns:
            dict with: links, total_pages, count, current_page, page_size, results
        """
        manager = UserProfile.objects.all_with_deleted() if include_deleted else UserProfile.objects
        queryset = self._profile_list_values(manager.order_by("-created_at"))

        if search:
            queryset = self._apply_search(queryset, search)

        # Apply pagination using the common utility. thumbnail comes back as a
        # raw storage path from .values(); _attach_profile_file_urls resolves
        # it to a usable URL.
        paginated_data = Paginator.paginate_queryset(queryset, page, page_size)
        return self._attach_profile_file_urls(paginated_data)

    def get_single_user(self, user_id: int) -> UserProfileEntity | None:
        """
        Get single user by ID.

        Args:
            user_id: ID of user to retrieve

        Returns:
            UserProfileEntity if found, else None
        """
        profile = self._ensure_profile(user_id)
        return self._to_profile_entity(profile) if profile else None

    @staticmethod
    def _ensure_profile(user_id: int, for_update: bool = False) -> UserProfile | None:
        """
        Fetch a user's profile, creating it if absent.

        The invariant "every User has a UserProfile" must hold for Users created
        outside this repository — `manage.py createsuperuser`, the Django admin,
        shell scripts, data imports. This used to be enforced by a post_save
        signal; that signal was removed (rules/architecture.md forbids signals),
        so the guarantee is restored here instead: explicit, visible, testable.

        Also backfills the denormalized identity columns when they are blank —
        a profile created without them (admin inline, get_or_create in a script)
        would otherwise serve empty username/email through the API.

        Returns None only when the User itself does not exist.

        for_update locks the profile row (and, through select_related, the
        auth_user row that update_user_profile also writes) for the remainder of
        the transaction. Opt-in rather than always-on: this method also serves
        read paths, and locking every reader would serialise them for nothing.
        """
        queryset = UserProfile.objects.select_related("user")
        if for_update:
            queryset = queryset.select_for_update()
        profile = queryset.filter(user=user_id).first()

        if profile is None:
            try:
                user = User.objects.get(pk=user_id)
            except User.DoesNotExist:
                return None

            profile, _ = UserProfile.objects.get_or_create(
                user=user,
                defaults={
                    "username": user.username,
                    "email": user.email,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                },
            )
            return profile

        # Profile exists — mirror any identity field that was left blank.
        stale = [
            field
            for field in ("username", "email", "first_name", "last_name")
            if not getattr(profile, field) and getattr(profile.user, field)
        ]
        if stale:
            for field in stale:
                setattr(profile, field, getattr(profile.user, field))
            profile.save(update_fields=stale + ["updated_at"])

        return profile

    @transaction.atomic
    def delete_user(self, user_id: int) -> None:
        """
        Soft delete user by ID (reversible).

        Sets is_deleted=True instead of hard deleting from database.
        The user can be restored later using the restore() method.

        Args:
            user_id: ID of user to delete
        """
        try:
            profile = UserProfile.objects.select_related("user").get(user=user_id)
            profile.is_deleted = True
            profile.save(update_fields=["is_deleted", "updated_at"])
            # Keep User.is_active in step: a soft-deleted profile must not be
            # able to authenticate. Atomic via the decorator on this method.
            profile.user.is_active = False
            profile.user.save(update_fields=["is_active"])
        except UserProfile.DoesNotExist:
            pass  # User doesn't exist, nothing to delete

    @transaction.atomic
    def restore_user(self, user_id: int) -> UserProfileEntity | None:
        """
        Restore a soft-deleted user by ID.

        Args:
            user_id: ID of user to restore

        Returns:
            UserProfileEntity if restored, None if user not found

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        try:
            profile = (
                UserProfile.objects.all_with_deleted().select_related("user").get(user=user_id)
            )
            profile.is_deleted = False
            profile.save(update_fields=["is_deleted", "updated_at"])
            profile.user.is_active = True
            profile.user.save(update_fields=["is_active"])
            return self._to_profile_entity(profile)
        except UserProfile.DoesNotExist:
            raise UserProfileNotFoundException()

    def deactivate_user(self, user_id: int) -> UserProfileEntity:
        """
        Deactivate a user by ID without deleting it (reversible via activate_user).

        Args:
            user_id: ID of user to deactivate

        Returns:
            UserProfileEntity

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        try:
            profile = UserProfile.objects.select_related("user").get(user=user_id)
            # Only User.is_active — is_deleted is untouched, so the profile stays
            # in the normal (non-deleted) list rather than vanishing from it.
            profile.user.is_active = False
            profile.user.save(update_fields=["is_active"])
            return self._to_profile_entity(profile)
        except UserProfile.DoesNotExist:
            raise UserProfileNotFoundException()

    def activate_user(self, user_id: int) -> UserProfileEntity:
        """
        Reactivate a user by ID previously deactivated via deactivate_user.

        Args:
            user_id: ID of user to activate

        Returns:
            UserProfileEntity

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        try:
            profile = UserProfile.objects.select_related("user").get(user=user_id)
            profile.user.is_active = True
            profile.user.save(update_fields=["is_active"])
            return self._to_profile_entity(profile)
        except UserProfile.DoesNotExist:
            raise UserProfileNotFoundException()

    def get_role_assignment(self, user_id: int) -> dict | None:
        """The user's role and the scope it applies to, or None if unassigned.

        One row answers both questions, so it is one query. The view used to ask
        twice — once for the role, once for the scope — with the ORM call inlined
        in the adapter layer.
        """
        user_role = (
            UserRole.objects.select_related("role")
            .only("role_id", "role__name", "scope_type", "scope_id")
            .filter(user_id=user_id)
            .first()
        )
        if user_role is None:
            return None

        return {
            "role_id": user_role.role_id,
            "role_name": user_role.role.name,
            "scope_type": user_role.scope_type,
            "scope_id": user_role.scope_id,
            "is_global": user_role.scope_type == UserRole.SCOPE_GLOBAL,
        }

    def lookup(
        self, search: str | None = None, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE
    ) -> dict:
        """Lean {id, label} page of users, for pickers.

        `id` is the User pk (not UserProfile's own), matching every other
        user-facing endpoint. The label is the person's name, falling back to
        username when both name parts are blank — UserProfile keeps all three
        denormalised, so this needs no join.

        Search reuses _apply_search (exact-id / short-substring / trigram)
        rather than the plain icontains lookup_page offers, so a picker ranks
        the same way the full user list does.
        """
        queryset = UserProfile.objects.all()
        if search:
            queryset = self._apply_search(queryset, search)

        label = Coalesce(
            NullIf(Trim(Concat("first_name", Value(" "), "last_name")), Value("")),
            "username",
        )
        return lookup_page(
            queryset,
            label=label,
            page=page,
            page_size=page_size,
            id_field="user_id",
        )

    def get_deleted_users(
        self, search: str | None = None, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE
    ) -> dict:
        """
        Get soft-deleted user profiles with DB-level pagination (for admin recovery).

        Args:
            search: Optional search term
            page: Page number (1-indexed, default: 1)
            page_size: Number of items per page (default: DEFAULT_PAGE_SIZE)

        Returns:
            dict with pagination metadata and deleted user data (matches CustomPagination format)
        """
        queryset = self._profile_list_values(
            UserProfile.objects.deleted_only().order_by("-updated_at")
        )

        if search:
            queryset = self._apply_search(queryset, search)

        # Apply pagination using common utility
        paginated_data = Paginator.paginate_queryset(queryset, page, page_size)
        return self._attach_profile_file_urls(paginated_data)

    @transaction.atomic
    def hard_delete_user(self, user_id: int) -> None:
        """
        Permanently delete user by ID (IRREVERSIBLE).

        WARNING: This completely removes the user from the database.
        This operation cannot be undone.

        Deletes:
        - UserProfile record (CASCADE will handle related data)
        - User record

        Args:
            user_id: ID of user to permanently delete

        Raises:
            UserProfileNotFoundException: If user profile not found
        """
        try:
            # Get the user profile (with soft deleted records)
            profile = UserProfile.objects.all_with_deleted().get(user=user_id)
            user = profile.user

            # Hard delete - permanently remove from database
            profile.delete()  # Django's actual delete(), not soft_delete()
            user.delete()  # Also delete the User record
        except UserProfile.DoesNotExist:
            raise UserProfileNotFoundException()

    @transaction.atomic
    def update_user_profile(
        self, user_id: int, entity: UpdateUserProfileEntity, image_file: Any = None
    ) -> UserProfileEntity:
        """
        Update user profile information.
        Synchronizes core User fields and denormalized Profile fields.
        """
        profile = self._ensure_profile(user_id, for_update=True)
        if profile is None:
            raise UserProfileNotFoundException()

        user = profile.user

        # Track exactly which columns changed so save() can use update_fields
        # (rules/performance.md) instead of rewriting every column.
        user_fields: list[str] = []
        profile_fields: list[str] = []

        for field in dataclasses.fields(entity):
            value = getattr(entity, field.name)
            if value is not None:
                # Update Core User fields
                if field.name in ["first_name", "last_name"]:
                    setattr(user, field.name, value)
                    user_fields.append(field.name)

                # Update UserProfile fields (including denormalized fields)
                if field.name != "image" and hasattr(profile, field.name):
                    setattr(profile, field.name, value)
                    profile_fields.append(field.name)

        # Handle explicit image upload
        if image_file:
            profile.image = image_file
            # Clear the stale thumbnail so the async task reprocesses.
            profile.thumbnail = None
            profile_fields += ["image", "thumbnail"]

        # Atomic persistence — skip the UPDATE entirely when nothing changed.
        if user_fields:
            user.save(update_fields=user_fields)
        if profile_fields:
            profile.save(update_fields=profile_fields + ["updated_at"])

        if image_file:
            transaction.on_commit(lambda: process_profile_image.delay(profile.pk))

        return self._to_profile_entity(profile)

    @transaction.atomic
    def delete_profile_image(self, user_id: int) -> None:
        """
        Delete user profile image and thumbnail.
        """
        try:
            profile = UserProfile.objects.get(user=user_id)
            profile.image = None
            profile.thumbnail = None
            profile.save(update_fields=["image", "thumbnail", "updated_at"])
        except UserProfile.DoesNotExist:
            raise UserProfileNotFoundException()
