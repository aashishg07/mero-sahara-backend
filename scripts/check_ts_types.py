"""Check docs/frontend/types.ts field names against docs/frontend/examples.json.

    python scripts/check_ts_types.py

Regenerate examples first:  pytest apps/tests/capture_examples.py
Exits 1 when an interface and a real response disagree on field names.
"""

import json
import re
import sys

TS = open("docs/frontend/types.ts").read()
EX = {i["key"]: i["response"] for i in json.load(open("docs/frontend/examples.json"))}

# interface -> (example key, path inside response)
MAP = {
    "Account": ("auth_me", None),
    "Family": ("family_get", None),
    "Parent": ("parent_get", None),
    "ServiceRequest": ("request_create", None),
    "Quotation": ("quote", None),
    "Task": ("task_family", None),
    "AssistantTask": ("asst_task", None),
    "WorkingHoursView": ("hours", None),
    "HoursApproval": ("hours", "approval"),
    "Invoice": ("invoices", "results.0"),
    "Payment": ("pay_initiate", None),
    "Compensation": ("compensations", "results.0"),
    "Earnings": ("earnings", None),
    "AppNotification": ("notifications", "results.0"),
    "EmergencyIncident": ("emergency", None),
    "TimelineEntry": ("timeline", "results.0"),
    "DashboardKpis": ("admin_dashboard", None),
    "Expense": ("expense", None),
    "TaskEvent": ("events", "results.0"),
    "WorkSession": ("hours_dashboard", "sessions.0"),
    "ReportTable": ("report", None),
    "AssistantBrief": ("task_family", "assistant_info"),
}
IGNORE_EXTRA_IN_RESPONSE = {"message"}  # mutation responses may add a top-level message
OPTIONAL_IN_TS = {"events"}  # detail-only fields


def fields(name):
    """Top-level property names of `interface name`, brace-depth aware so nested
    inline object types and one-line interfaces don't leak into the result."""
    m = re.search(rf"export interface {name}(?: extends (\w+))? \{{", TS)
    i, depth, out, cur = m.end(), 1, set(), ""
    while depth:
        ch = TS[i]
        if ch in "{[(":
            depth += 1 if ch == "{" else 0
            if ch != "{":
                cur += ch
        elif ch == "}":
            depth -= 1
        if depth == 1 and ch in ";\n,":
            pm = re.match(r"\s*(\w+)\??:", cur)
            if pm:
                out.add(pm.group(1))
            cur = ""
        elif depth >= 1 and not (ch == "{" and depth == 2 and False):
            cur += ch if depth == 1 or True else ""
        i += 1
    pm = re.match(r"\s*(\w+)\??:", cur)
    if pm:
        out.add(pm.group(1))
    return out | (fields(m.group(1)) if m.group(1) else set())


bad = 0
for name, (key, path) in MAP.items():
    node = EX[key]
    for part in path.split(".") if path else []:
        node = node[int(part)] if part.isdigit() else node[part]
    if node is None:
        continue
    real, ts = set(node), fields(name)
    missing_in_ts = real - ts - IGNORE_EXTRA_IN_RESPONSE
    extra_in_ts = ts - real - OPTIONAL_IN_TS
    if missing_in_ts or extra_in_ts:
        bad += 1
        print(
            f"{name}: response has but TS lacks {sorted(missing_in_ts)}; TS has but response lacks {sorted(extra_in_ts)}"
        )
print("OK" if not bad else f"{bad} interface(s) disagree")
sys.exit(1 if bad else 0)
