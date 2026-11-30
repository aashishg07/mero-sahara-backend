from celery import shared_task


@shared_task
def mark_overdue_invoices():
    from .usecases import mark_overdue

    return mark_overdue()
