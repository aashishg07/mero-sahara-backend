from celery import shared_task


@shared_task
def expire_stale_quotations():
    from .usecases import expire_stale_quotations as run

    return run()
