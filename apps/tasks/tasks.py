from celery import shared_task


@shared_task
def send_task_reminders():
    from .tracking import send_reminders

    return send_reminders()
