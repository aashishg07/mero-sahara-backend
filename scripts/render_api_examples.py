"""Render docs/frontend/API_EXAMPLES.md from docs/frontend/examples.json (run from repo root)."""

import json
import re

items = json.load(open("docs/frontend/examples.json"))
by = {i["key"]: i for i in items}


def trim(o, depth=0):
    """Shorten long lists so the doc stays readable (keep first element)."""
    if isinstance(o, list):
        return [trim(x, depth + 1) for x in o[:1]] + (["…"] if len(o) > 1 else [])
    if isinstance(o, dict):
        return {k: trim(v, depth + 1) for k, v in o.items()}
    return o


def block(i):
    out = [
        f"#### {i['title']}",
        "",
        f"`{i['method']} {re.sub(r'^/api/v1', '', i['path'])}` — *who:* {i['who']}",
        "",
    ]
    if i["request"] is not None:
        out += [
            "Request",
            "```json",
            json.dumps(i["request"], indent=2, ensure_ascii=False)
            if i["request"] != "<multipart>"
            else "multipart/form-data (see fields in the guide)",
            "```",
            "",
        ]
    out += [
        f"Response **{i['status']}**",
        "```json",
        json.dumps(trim(i["response"]), indent=2, ensure_ascii=False)
        if i["response"] is not None
        else "(empty)",
        "```",
        "",
    ]
    return "\n".join(out)


SECTIONS = [
    (
        "1. Authentication & errors",
        [
            "auth_signup",
            "auth_login",
            "auth_login_bad",
            "auth_me",
            "admin_me",
            "request_validation_error",
            "forbidden",
            "not_found",
            "approve_again",
            "start_again",
        ],
    ),
    (
        "2. Families, invitations, parents",
        [
            "family_create",
            "family_get",
            "family_catalog",
            "family_members",
            "invitation_create",
            "parent_create",
            "parent_get",
            "parent_access",
        ],
    ),
    (
        "3. Catalog → request → quotation → task",
        [
            "services_list",
            "request_create",
            "quote",
            "approve_quotation",
            "convert",
            "eligible",
            "assign",
        ],
    ),
    (
        "4. Assistant executes the task",
        [
            "asst_task",
            "acknowledge",
            "arrive",
            "start",
            "pause",
            "resume",
            "expense",
            "complete",
            "hours",
        ],
    ),
    (
        "5. Admin review: hours, expenses, money",
        ["hours_dashboard", "expense_approve", "hours_approve", "payouts"],
    ),
    (
        "6. What family / parent / assistant see afterwards",
        ["task_family", "events", "timeline", "earnings", "compensations", "review"],
    ),
    (
        "7. Invoices & payments",
        ["invoices", "invoice_pdf", "providers", "bank_initiate", "pay_initiate", "pay_verify"],
    ),
    ("8. Notifications, emergency, support", ["notifications", "emergency", "ticket"]),
    ("9. Admin dashboard, reports, audit", ["admin_dashboard", "report", "audit"]),
]
used = {k for _, ks in SECTIONS for k in ks}
assert used == set(by), set(by) ^ used
md = [
    "# Mero Sahara API — real request/response examples",
    "",
    "Generated from the running API by `pytest apps/tests/capture_examples.py` (one coherent scenario: a family requests a hospital visit, an assistant does it, money moves). "
    "Every response below is real output, not hand-written. Long lists are trimmed to their first item (`…`); JWTs are replaced with `<jwt>`; ids differ per run.",
    "",
    "Companion files: [`../FRONTEND_INTEGRATION.md`](../FRONTEND_INTEGRATION.md) (rules, state machines, screen map), [`types.ts`](types.ts), [`api-client.ts`](api-client.ts), [`flutter_client.md`](flutter_client.md).",
    "",
    "Remember: bodies are **not** wrapped in `data`; lists are `{links,total_pages,count,current_page,page_size,results}` (a few are bare arrays); money/hours are strings; errors are `{message, code, errors?}`.",
    "",
]
for title, keys in SECTIONS:
    md += [f"## {title}", ""] + [block(by[k]) for k in keys]
open("docs/frontend/API_EXAMPLES.md", "w").write("\n".join(md))
print(len("\n".join(md).splitlines()), "lines")
