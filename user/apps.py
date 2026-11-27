from django.apps import AppConfig


class UserConfig(AppConfig):
    name = "user"

    # No ready() signal wiring by design. Profile creation happens explicitly
    # in UserRepo.create_user(); image processing is a Celery task
    # (user/tasks/images.py). See rules/architecture.md — signals hide control
    # flow and are untestable.
