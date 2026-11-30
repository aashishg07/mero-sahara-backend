from django.urls import path

from common.drf import crud_urls

from .views import AdminExpenseCategoryViewSet, AdminExpenseViewSet, ExpenseViewSet

U = ExpenseViewSet.as_view
A = AdminExpenseViewSet.as_view
urlpatterns = [
    path("expenses/categories/", U({"get": "categories"}), name="expense-categories"),
    path("expenses/<int:pk>/", U({"get": "retrieve"}), name="expense-item"),
    path(
        "tasks/<int:task_id>/expenses/",
        U({"get": "task_expenses", "post": "task_expenses"}),
        name="task-expenses",
    ),
    path("admin/expenses/", A({"get": "list"}), name="admin-expenses"),
    path("admin/expenses/<int:pk>/", A({"get": "retrieve"}), name="admin-expense-item"),
    path("admin/expenses/<int:pk>/approve/", A({"post": "approve"}), name="admin-expense-approve"),
    path("admin/expenses/<int:pk>/reject/", A({"post": "reject"}), name="admin-expense-reject"),
    *crud_urls("admin/expense-categories", AdminExpenseCategoryViewSet, "admin-expense-category"),
]
