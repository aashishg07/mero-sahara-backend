"""Settings for the test suite. Referenced by pyproject.toml's
DJANGO_SETTINGS_MODULE — never import it from application code.

Its only job is to run the suite with the profilers off, by forcing DEBUG
before config.settings is imported.

Why it has to exist: django-silk installs a global SQLCompiler.execute_sql
hook and decides per query whether to profile by reading a thread-local
`DataCollector().request`. That thread-local outlives the request that set it,
so every ORM query issued afterwards in the same worker gets an extra
`EXPLAIN` — and silk also writes its own request/query rows. The query-count
assertions in user/tests/test_repo_query_hygiene.py then fail, five of them,
depending purely on whether an earlier test in the same run made an HTTP
request. Running `pytest user/tests/test_repo_query_hygiene.py` alone passed;
`pytest user` failed.

DEBUG is what decides whether silk and debug-toolbar are installed at all
(config.settings PROFILING_APPS), and .github/workflows/ci.yml already runs
the suite with DEBUG=False — so `pytest` locally was measuring a different
application than CI and going red on tests CI called green. This makes them
agree whatever a developer's .env says.

A root conftest.py cannot do this: pytest-django calls django.setup() from its
own pytest_load_initial_conftests hook, which runs before the rootdir conftest
module is imported, so settings are already read by then.
"""

import os

os.environ["DEBUG"] = "False"
# config.settings fails fast on an empty ALLOWED_HOSTS once DEBUG is off, which
# would turn a .env without it into an ImproperlyConfigured at collection time.
# `testserver` is what Django's test client sends as Host.
os.environ.setdefault("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")

from config.settings import *  # noqa: E402, F403
