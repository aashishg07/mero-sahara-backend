"""Admin reports (SRS §5.9). Each report is a function returning
{"title", "columns", "rows"} so every export format shares one source."""

from decimal import Decimal

from django.db.models import Avg, Count, F, Sum
from django.utils import timezone

from apps.assistants.models import Assistant
from apps.compensation.models import Compensation
from apps.emergencies.models import EmergencyIncident
from apps.expenses.models import Expense
from apps.invoices.models import Invoice
from apps.reviews.models import Review
from apps.service_requests.models import ServiceRequest
from apps.services.models import ServiceArea
from apps.tasks.models import Task


def _s(v):
    return str(v) if isinstance(v, Decimal) else v


def _window(qs, field, d_from, d_to):
    if d_from:
        qs = qs.filter(**{f"{field}__date__gte": d_from})
    if d_to:
        qs = qs.filter(**{f"{field}__date__lte": d_to})
    return qs


def service_demand(f, t):
    qs = _window(ServiceRequest.objects.exclude(status="draft"), "created_at", f, t)
    rows = (
        qs.values("service__category__name", "service__name").annotate(n=Count("id")).order_by("-n")
    )
    return {
        "title": "Service demand",
        "columns": ["Category", "Service", "Requests"],
        "rows": [[r["service__category__name"], r["service__name"], r["n"]] for r in rows],
    }


def revenue_by_service(f, t):
    qs = _window(Invoice.objects.all(), "issued_at", f, t)
    rows = (
        qs.values("task__service__name")
        .annotate(billed=Sum("total_amount"), collected=Sum("amount_paid"), n=Count("id"))
        .order_by("-billed")
    )
    return {
        "title": "Revenue by service",
        "columns": ["Service", "Invoices", "Billed (NPR)", "Collected (NPR)"],
        "rows": [
            [r["task__service__name"], r["n"], _s(r["billed"]), _s(r["collected"])] for r in rows
        ],
    }


def revenue_by_location(f, t):
    qs = _window(Invoice.objects.select_related("task"), "issued_at", f, t)
    rows, covered = [], set()
    for area in ServiceArea.objects.filter(boundary__isnull=False):
        sub = qs.filter(task__location__within=area.boundary)
        agg = sub.aggregate(n=Count("id"), billed=Sum("total_amount"), collected=Sum("amount_paid"))
        covered.update(sub.values_list("pk", flat=True))
        rows.append([area.name, agg["n"], _s(agg["billed"] or 0), _s(agg["collected"] or 0)])
    rest = qs.exclude(pk__in=covered).aggregate(
        n=Count("id"), billed=Sum("total_amount"), collected=Sum("amount_paid")
    )
    rows.append(
        [
            "Unlocated / outside areas",
            rest["n"],
            _s(rest["billed"] or 0),
            _s(rest["collected"] or 0),
        ]
    )
    return {
        "title": "Revenue by location",
        "columns": ["Area", "Invoices", "Billed (NPR)", "Collected (NPR)"],
        "rows": rows,
    }


def task_completion_rate(f, t):
    qs = _window(Task.objects.all(), "created_at", f, t)
    total = qs.count()
    done = qs.filter(status="completed").count()
    cancelled = qs.filter(status="cancelled").count()
    rate = round(done / total * 100, 1) if total else 0
    return {
        "title": "Task completion rate",
        "columns": ["Tasks", "Completed", "Cancelled", "Completion rate %"],
        "rows": [[total, done, cancelled, rate]],
    }


def average_task_duration(f, t):
    from apps.attendance.models import WorkSession

    qs = _window(
        Task.objects.filter(status__in=["completed", "awaiting_completion_review"]),
        "created_at",
        f,
        t,
    )
    rows = []
    for r in qs.values("service__name").annotate(n=Count("id")):
        secs = (
            WorkSession.objects.filter(
                task__in=qs.filter(service__name=r["service__name"])
            ).aggregate(s=Sum("calculated_duration"))["s"]
            or 0
        )
        rows.append([r["service__name"], r["n"], round(secs / 3600 / r["n"], 2) if r["n"] else 0])
    return {
        "title": "Average task duration",
        "columns": ["Service", "Tasks", "Avg hours"],
        "rows": rows,
    }


def assistant_performance(f, t):
    rows = []
    for a in Assistant.objects.select_related("user__account"):
        tasks = _window(Task.objects.filter(assistant=a), "created_at", f, t)
        rev = Review.objects.filter(assistant=a).aggregate(avg=Avg("rating"), n=Count("id"))
        rows.append(
            [
                a.user.account.full_name,
                tasks.filter(status="completed").count(),
                tasks.count(),
                round(rev["avg"], 2) if rev["avg"] else None,
                rev["n"],
                a.complaints.count(),
            ]
        )
    rows.sort(key=lambda r: -r[1])
    return {
        "title": "Assistant performance",
        "columns": ["Assistant", "Completed", "Assigned", "Avg rating", "Reviews", "Complaints"],
        "rows": rows,
    }


def assistant_availability(f, t):
    rows = (
        Assistant.objects.values("verification_status", "availability_status")
        .annotate(n=Count("id"))
        .order_by("verification_status")
    )
    return {
        "title": "Assistant availability",
        "columns": ["Verification", "Availability", "Assistants"],
        "rows": [[r["verification_status"], r["availability_status"], r["n"]] for r in rows],
    }


def cancellation_rate(f, t):
    reqs = _window(ServiceRequest.objects.exclude(status="draft"), "created_at", f, t)
    tasks = _window(Task.objects.all(), "created_at", f, t)
    rc, tc = reqs.filter(status="cancelled").count(), tasks.filter(status="cancelled").count()
    return {
        "title": "Cancellation rate",
        "columns": [
            "Requests",
            "Cancelled requests",
            "Tasks",
            "Cancelled tasks",
            "Task cancellation %",
        ],
        "rows": [
            [
                reqs.count(),
                rc,
                tasks.count(),
                tc,
                round(tc / tasks.count() * 100, 1) if tasks.count() else 0,
            ]
        ],
    }


def customer_payment_status(f, t):
    rows = (
        _window(Invoice.objects.all(), "issued_at", f, t)
        .values("status")
        .annotate(n=Count("id"), total=Sum("total_amount"), paid=Sum("amount_paid"))
    )
    return {
        "title": "Customer payment status",
        "columns": ["Status", "Invoices", "Total (NPR)", "Paid (NPR)"],
        "rows": [[r["status"], r["n"], _s(r["total"]), _s(r["paid"])] for r in rows],
    }


def compensation_payable(f, t):
    rows = []
    qs = _window(
        Compensation.objects.select_related("assistant__user__account").prefetch_related(
            "adjustments", "payouts"
        ),
        "approved_at",
        f,
        t,
    )
    per = {}
    for c in qs:
        d = per.setdefault(c.assistant.user.account.full_name, [0, Decimal("0"), Decimal("0")])
        d[0] += 1
        d[1] += c.effective_amount
        d[2] += c.outstanding_amount
    for name, (n, earned, out) in per.items():
        rows.append([name, n, _s(earned), _s(out)])
    return {
        "title": "Assistant compensation payable",
        "columns": ["Assistant", "Tasks", "Earned (NPR)", "Outstanding (NPR)"],
        "rows": rows,
    }


def expense_distribution(f, t):
    rows = (
        _window(Expense.objects.all(), "created_at", f, t)
        .values("category__name", "approval_status")
        .annotate(n=Count("id"), total=Sum("amount"))
        .order_by("category__name")
    )
    return {
        "title": "Expense distribution",
        "columns": ["Category", "Status", "Count", "Total (NPR)"],
        "rows": [[r["category__name"], r["approval_status"], r["n"], _s(r["total"])] for r in rows],
    }


def emergency_incidents(f, t):
    rows = (
        _window(EmergencyIncident.objects.all(), "created_at", f, t)
        .values("category", "status")
        .annotate(n=Count("id"))
    )
    return {
        "title": "Emergency incidents",
        "columns": ["Category", "Status", "Incidents"],
        "rows": [[r["category"], r["status"], r["n"]] for r in rows],
    }


def customer_satisfaction(f, t):
    qs = _window(Review.objects.all(), "created_at", f, t)
    a = qs.aggregate(
        n=Count("id"),
        r=Avg("rating"),
        q=Avg("service_quality"),
        p=Avg("professionalism"),
        u=Avg("punctuality"),
    )
    rd = lambda v: round(v, 2) if v is not None else None  # noqa: E731
    return {
        "title": "Customer satisfaction",
        "columns": ["Reviews", "Rating", "Service quality", "Professionalism", "Punctuality"],
        "rows": [[a["n"], rd(a["r"]), rd(a["q"]), rd(a["p"]), rd(a["u"])]],
    }


REPORTS = {
    "service-demand": service_demand,
    "revenue-by-service": revenue_by_service,
    "revenue-by-location": revenue_by_location,
    "task-completion-rate": task_completion_rate,
    "average-task-duration": average_task_duration,
    "assistant-performance": assistant_performance,
    "assistant-availability": assistant_availability,
    "cancellation-rate": cancellation_rate,
    "customer-payment-status": customer_payment_status,
    "compensation-payable": compensation_payable,
    "expense-distribution": expense_distribution,
    "emergency-incidents": emergency_incidents,
    "customer-satisfaction": customer_satisfaction,
}


def dashboard() -> dict:
    from django.contrib.auth import get_user_model

    from apps.parents.models import Parent
    from apps.support.models import SupportTicket

    User = get_user_model()
    tasks = Task.objects
    unpaid = Invoice.objects.exclude(status__in=["paid", "refunded"])
    payable = [
        c.outstanding_amount
        for c in Compensation.objects.prefetch_related("adjustments", "payouts")
    ]
    from apps.compensation.models import AssistantPayout

    return {
        "total_customers": User.objects.filter(account__user_type="customer").count(),
        "total_parents": Parent.objects.filter(is_active=True).count(),
        "total_assistants": Assistant.objects.count(),
        "pending_assistant_verifications": Assistant.objects.filter(
            verification_status__in=["submitted", "under_review"]
        ).count(),
        "pending_service_requests": ServiceRequest.objects.filter(
            status__in=["submitted", "under_review", "clarification_required"]
        ).count(),
        "open_job_requests": ServiceRequest.objects.filter(status="open").count(),
        "pending_quotations": ServiceRequest.objects.filter(
            status__in=["quotation_prepared", "awaiting_approval"]
        ).count(),
        "tasks_awaiting_assignment": tasks.filter(status="awaiting_assignment").count(),
        "active_tasks": tasks.filter(
            status__in=["assigned", "accepted", "scheduled", "in_progress", "paused"]
        ).count(),
        "completed_tasks": tasks.filter(status="completed").count(),
        "cancelled_tasks": tasks.filter(status="cancelled").count(),
        "disputed_tasks": tasks.filter(status="disputed").count(),
        "total_revenue": str(
            Invoice.objects.aggregate(s=Sum("amount_paid"))["s"] or Decimal("0.00")
        ),
        "outstanding_customer_invoices": str(
            unpaid.aggregate(s=Sum(F("total_amount") - F("amount_paid")))["s"] or Decimal("0.00")
        ),
        "assistant_compensation_payable": str(sum(payable, Decimal("0.00"))),
        "pending_assistant_payouts": AssistantPayout.objects.filter(
            payout_status="pending"
        ).count(),
        "open_support_tickets": SupportTicket.objects.exclude(
            status__in=["resolved", "closed"]
        ).count(),
        "open_emergency_incidents": EmergencyIncident.objects.filter(
            status__in=EmergencyIncident.OPEN
        ).count(),
        "currency": "NPR",
        "generated_at": timezone.now().isoformat(),
    }
