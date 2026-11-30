from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.notifications import types as ntypes
from apps.notifications.services import notify, notify_staff
from common.exceptions import (
    ConflictException,
    InvalidInputException,
    ObjectNotFoundException,
)
from common.utils.money import money

from .models import Expense, ExpenseCategory

MAX_EXPENSE = 1_000_000


@transaction.atomic
def submit_expense(user, task_id, category_id, description, amount, receipt=None) -> Expense:
    from apps.invoices.models import Invoice
    from apps.tasks.models import Task
    from apps.tasks.usecases import lock_task

    task = lock_task(task_id)
    if task.assistant is None or task.assistant.user_id != user.pk:
        raise ObjectNotFoundException("Task not found")
    if task.status not in (
        Task.Status.IN_PROGRESS,
        Task.Status.PAUSED,
        Task.Status.AWAITING_COMPLETION_REVIEW,
    ):
        raise ConflictException(
            "Expenses can be submitted while the task is in progress or awaiting review"
        )
    if Invoice.objects.filter(task=task).exists():
        raise ConflictException("The invoice for this task has already been issued")
    category = ExpenseCategory.objects.filter(pk=category_id, is_active=True).first()
    if category is None:
        raise InvalidInputException("Unknown expense category")
    amount = money(amount)
    if amount <= 0 or amount > MAX_EXPENSE:
        raise InvalidInputException("Invalid amount")
    expense = Expense.objects.create(
        task=task,
        assistant=task.assistant,
        category=category,
        description=description.strip(),
        amount=amount,
        receipt_file=receipt,
    )
    audit.record(user, "expense.submitted", expense, new={"amount": str(amount), "task": task.pk})
    notify_staff(
        "manage_expenses",
        ntypes.GENERAL,
        "Expense to review",
        f"NPR {amount} on task {task.pk}",
        related=expense,
    )
    return expense


def _review(admin, expense_id, status, reason="", notes=""):
    from apps.invoices import usecases as invoices
    from apps.invoices.models import Invoice

    with transaction.atomic():
        expense = (
            Expense.objects.select_for_update(of=("self",))
            .select_related("task", "assistant__user")
            .filter(pk=expense_id)
            .first()
        )
        if expense is None:
            raise ObjectNotFoundException("Expense not found")
        if expense.approval_status != Expense.Status.PENDING:
            raise ConflictException(f"This expense is already {expense.approval_status}")
        if Invoice.objects.filter(task=expense.task).exists():
            raise ConflictException("The invoice for this task was already issued")
        if status == Expense.Status.REJECTED and not reason.strip():
            raise InvalidInputException("A rejection reason is required")
        expense.approval_status, expense.reviewed_by, expense.reviewed_at = (
            status,
            admin,
            timezone.now(),
        )
        expense.rejection_reason, expense.review_notes = reason[:500], notes[:500]
        expense.save()
        audit.record(
            admin,
            f"expense.{status}",
            expense,
            new={"amount": str(expense.amount), "reason": reason},
        )
        notify(
            expense.assistant.user,
            ntypes.GENERAL,
            f"Expense {status}",
            f"NPR {expense.amount}: {reason or 'OK'}",
            related=expense,
        )
        invoices.try_generate_for_task(expense.task_id, admin)
        return expense


def approve_expense(admin, expense_id, notes=""):
    return _review(admin, expense_id, Expense.Status.APPROVED, notes=notes)


def reject_expense(admin, expense_id, reason, notes=""):
    return _review(admin, expense_id, Expense.Status.REJECTED, reason, notes)
