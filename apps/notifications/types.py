"""Notification event catalogue (SRS §4.18).

`ESSENTIAL` events always go out on every channel regardless of preferences
("users should be able to configure non-essential notification preferences").
"""

REGISTRATION_VERIFICATION = "registration_verification"
FAMILY_INVITATION = "family_invitation"
INVITATION_ACCEPTED = "invitation_accepted"
REQUEST_SUBMITTED = "request_submitted"
REQUEST_CLARIFICATION = "request_clarification"
QUOTATION_PREPARED = "quotation_prepared"
QUOTATION_DECIDED = "quotation_decided"
ASSISTANT_ASSIGNED = "assistant_assigned"
ASSIGNMENT_ACCEPTED = "assignment_accepted"
ASSISTANT_ARRIVED = "assistant_arrived"
TASK_STARTED = "task_started"
TASK_PAUSED = "task_paused"
TASK_RESUMED = "task_resumed"
TASK_COMPLETED = "task_completed"
HOURS_SUBMITTED = "hours_submitted"
HOURS_APPROVED = "hours_approved"
INVOICE_GENERATED = "invoice_generated"
PAYMENT_RECEIVED = "payment_received"
COMPENSATION_PAYABLE = "compensation_payable"
PAYOUT_PROCESSED = "payout_processed"
EMERGENCY_SUBMITTED = "emergency_submitted"
SUPPORT_RESPONSE = "support_response"
VERIFICATION_DECISION = "verification_decision"
GENERAL = "general"

ESSENTIAL = {
    REGISTRATION_VERIFICATION,
    FAMILY_INVITATION,
    QUOTATION_PREPARED,
    INVOICE_GENERATED,
    PAYMENT_RECEIVED,
    EMERGENCY_SUBMITTED,
    ASSISTANT_ASSIGNED,
    COMPENSATION_PAYABLE,
    PAYOUT_PROCESSED,
    VERIFICATION_DECISION,
}

ALL_TYPES = [
    v
    for k, v in sorted(globals().items())
    if k.isupper() and isinstance(v, str) and k != "ESSENTIAL"
]
