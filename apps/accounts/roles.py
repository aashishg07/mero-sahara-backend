"""Administrative roles (SRS §2.4).

Roles are Django Groups holding `accounts.<code>` permissions, so they are
role-based AND configurable through the existing role/permission APIs. The
groups below are created once by post_migrate and never overwritten afterwards:
an operator's edits to a group's permissions survive redeploys.
"""

STAFF_PERMISSIONS = {
    "view_dashboard": "View the admin dashboard",
    "manage_customers": "View/suspend customers, families and parents",
    "manage_assistants": "Review documents and verify assistants",
    "manage_services": "Manage the service catalog",
    "manage_pricing": "Manage platform rates and billing settings",
    "manage_assistant_rates": "Manage assistant compensation rates",
    "manage_requests": "Review requests and prepare quotations",
    "manage_tasks": "Assign and monitor tasks",
    "manage_attendance": "Review and approve working hours",
    "manage_expenses": "Approve or reject expenses",
    "manage_compensation": "View and adjust assistant compensation",
    "manage_payouts": "Record and mark assistant payouts",
    "manage_invoices": "View and manage invoices",
    "manage_payments": "View/reconcile customer payments",
    "manage_refunds": "Process refunds",
    "manage_support": "Handle support tickets",
    "manage_emergencies": "Review emergency incidents",
    "manage_reviews": "Moderate reviews and resolve complaints",
    "view_reports": "View and export reports",
    "manage_staff": "Manage administrative users",
    "view_audit_logs": "View audit logs",
    "manage_settings": "Change system settings",
}

ROLE_DEFINITIONS = {
    "Super Administrator": list(STAFF_PERMISSIONS),
    "Operations Manager": [
        "view_dashboard",
        "manage_customers",
        "manage_requests",
        "manage_tasks",
        "manage_attendance",
        "manage_expenses",
        "manage_support",
        "manage_emergencies",
        "manage_reviews",
        "view_reports",
    ],
    "Assistant Verification Officer": ["view_dashboard", "manage_assistants"],
    "Service Manager": [
        "view_dashboard",
        "manage_services",
        "manage_pricing",
        "manage_requests",
        "manage_tasks",
    ],
    "Finance Officer": [
        "view_dashboard",
        "manage_assistant_rates",
        "manage_expenses",
        "manage_compensation",
        "manage_payouts",
        "manage_invoices",
        "manage_payments",
        "manage_refunds",
        "view_reports",
    ],
    "Customer Support Agent": [
        "view_dashboard",
        "manage_customers",
        "manage_support",
        "manage_emergencies",
        "manage_reviews",
    ],
}


def seed_staff_roles(sender=None, **kwargs):
    from django.contrib.auth.models import Group, Permission

    perms = {
        p.codename: p
        for p in Permission.objects.filter(
            content_type__app_label="accounts", codename__in=STAFF_PERMISSIONS
        )
    }
    if len(perms) != len(STAFF_PERMISSIONS):
        return  # permissions not created yet (first migrate pass)
    for name, codes in ROLE_DEFINITIONS.items():
        group, created = Group.objects.get_or_create(name=name)
        if created:
            group.permissions.set([perms[c] for c in codes])
