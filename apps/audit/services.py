import logging

from .context import get_client_ip_ctx
from .models import AuditLog

logger = logging.getLogger(__name__)


def _actor(user):
    return user if user is not None and getattr(user, "is_authenticated", False) else None


def record(actor, action, entity, old=None, new=None, note=""):
    """Write an audit row. Call inside the same transaction as the change so the
    log and the change commit (or roll back) together.

    `entity` is a model instance, or an (entity_type, entity_id) tuple.
    """
    if isinstance(entity, tuple):
        entity_type, entity_id = entity
    else:
        entity_type, entity_id = entity.__class__.__name__, entity.pk
    return AuditLog.objects.create(
        actor=_actor(actor),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        old_values=old,
        new_values=new,
        note=note[:500],
        ip_address=get_client_ip_ctx(),
    )
