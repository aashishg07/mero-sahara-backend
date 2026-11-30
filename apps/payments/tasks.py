from celery import shared_task


@shared_task
def reconcile_pending_payments():
    from .usecases import reconcile_pending

    return reconcile_pending()
