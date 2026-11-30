"""Parent care timeline (SRS §4.19): a chronological record built from facts
that already exist — no separate write path to drift out of sync."""

from datetime import datetime

from apps.expenses.models import Expense

from .models import Task, TaskAttachment

START_OF_TIME = datetime.min


def build_timeline(
    parent_id, *, date_from=None, date_to=None, category=None, status=None, assistant=None
):
    tasks = Task.objects.filter(parent_id=parent_id).select_related(
        "service__category", "assistant__user__account"
    )
    if category:
        tasks = tasks.filter(service__category_id=category)
    if status:
        tasks = tasks.filter(status=status)
    if assistant:
        tasks = tasks.filter(assistant_id=assistant)
    task_ids = list(tasks.values_list("pk", flat=True))
    entries = []
    for t in tasks:
        who = t.assistant.user.account.full_name if t.assistant else None
        entries.append(
            {
                "type": "task",
                "at": t.completion_confirmed_at or t.actual_end or t.scheduled_start,
                "task": t.pk,
                "title": t.service.name,
                "category": t.service.category.name,
                "status": t.status,
                "assistant": who,
                "summary": f"{t.service.name} — {t.get_status_display()}",
            }
        )
        if t.completion_report:
            entries.append(
                {
                    "type": "report",
                    "at": t.completion_submitted_at,
                    "task": t.pk,
                    "title": "Task report",
                    "category": t.service.category.name,
                    "status": t.status,
                    "assistant": who,
                    "summary": t.completion_report,
                }
            )
        if t.completion_confirmed_at:
            entries.append(
                {
                    "type": "family_confirmation",
                    "at": t.completion_confirmed_at,
                    "task": t.pk,
                    "title": "Completion confirmed",
                    "category": t.service.category.name,
                    "status": t.status,
                    "assistant": who,
                    "summary": "A family member confirmed the task was completed",
                }
            )
    cat_by_task = {t.pk: t.service.category.name for t in tasks}
    for e in Expense.objects.filter(
        task_id__in=task_ids, approval_status="approved"
    ).select_related("category"):
        entries.append(
            {
                "type": "expense",
                "at": e.reviewed_at or e.created_at,
                "task": e.task_id,
                "title": f"Expense: {e.category.name}",
                "category": cat_by_task.get(e.task_id),
                "status": "approved",
                "assistant": None,
                "summary": f"{e.description} — NPR {e.amount}",
            }
        )
    for a in TaskAttachment.objects.filter(
        task_id__in=task_ids, attachment_type__in=["report", "document"]
    ):
        entries.append(
            {
                "type": "document",
                "at": a.created_at,
                "task": a.task_id,
                "title": "Document uploaded",
                "category": cat_by_task.get(a.task_id),
                "status": "",
                "assistant": None,
                "summary": a.description or "Document",
            }
        )
    if date_from:
        entries = [e for e in entries if e["at"] and e["at"].date() >= date_from]
    if date_to:
        entries = [e for e in entries if e["at"] and e["at"].date() <= date_to]
    entries = [e for e in entries if e["at"]]
    entries.sort(key=lambda e: e["at"], reverse=True)
    return entries
