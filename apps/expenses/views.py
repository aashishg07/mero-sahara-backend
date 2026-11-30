from rest_framework import viewsets

from apps.families import permissions as fp
from apps.parents.access import require_parent_permission
from common.drf import HasStaffPermission, StaffCRUDViewSet, get_or_404, paginate
from common.utils import APIResponse

from . import usecases
from .models import Expense, ExpenseCategory
from .serializers import (
    ExpenseCategorySerializer,
    ExpenseSerializer,
    ExpenseSubmitSerializer,
    ReviewSerializer,
)


def _qs():
    return Expense.objects.select_related("category")


class ExpenseViewSet(viewsets.ViewSet):
    def categories(self, request):
        return APIResponse.list(
            paginate(
                request, ExpenseCategory.objects.filter(is_active=True), ExpenseCategorySerializer
            )
        )

    def task_expenses(self, request, task_id=None):
        """GET lists (family/parent: those who may see the task; assistant: own task); POST submits (assistant)."""
        from apps.tasks.models import Task

        if request.method == "POST":
            s = ExpenseSubmitSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            d = s.validated_data
            e = usecases.submit_expense(
                request.user,
                task_id,
                d["category"],
                d["description"],
                d["amount"],
                d.get("receipt"),
            )
            return APIResponse.created(ExpenseSerializer(e).data)
        task = get_or_404(Task.objects.select_related("assistant"), pk=task_id)
        is_assignee = task.assistant is not None and task.assistant.user_id == request.user.pk
        if not is_assignee:
            require_parent_permission(request.user, task.parent_id, fp.VIEW_TASKS)
        return APIResponse.list(paginate(request, _qs().filter(task=task), ExpenseSerializer))

    def retrieve(self, request, pk=None):
        e = get_or_404(_qs().select_related("task"), pk=pk)
        if not (e.assistant.user_id == request.user.pk):
            require_parent_permission(request.user, e.task.parent_id, fp.VIEW_TASKS)
        return APIResponse.retrieve(ExpenseSerializer(e).data)


class AdminExpenseViewSet(viewsets.ViewSet):
    permission_classes = [HasStaffPermission]
    staff_permission = "manage_expenses"

    def list(self, request):
        qs = _qs().order_by("-created_at")
        p = request.query_params
        if p.get("approval_status"):
            qs = qs.filter(approval_status=p["approval_status"])
        if p.get("task"):
            qs = qs.filter(task_id=p["task"])
        if p.get("assistant"):
            qs = qs.filter(assistant_id=p["assistant"])
        return APIResponse.list(paginate(request, qs, ExpenseSerializer))

    def retrieve(self, request, pk=None):
        return APIResponse.retrieve(ExpenseSerializer(get_or_404(_qs(), pk=pk)).data)

    def approve(self, request, pk=None):
        s = ReviewSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return APIResponse.success(
            ExpenseSerializer(
                usecases.approve_expense(request.user, pk, s.validated_data["notes"])
            ).data
        )

    def reject(self, request, pk=None):
        s = ReviewSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        e = usecases.reject_expense(
            request.user, pk, s.validated_data["reason"], s.validated_data["notes"]
        )
        return APIResponse.success(ExpenseSerializer(e).data)


class AdminExpenseCategoryViewSet(StaffCRUDViewSet):
    model = ExpenseCategory
    serializer_class = ExpenseCategorySerializer
    staff_permission = "manage_expenses"
    filter_fields = ("is_active",)
    ordering = ("name",)
