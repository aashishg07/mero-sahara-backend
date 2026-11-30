# Mero Sahara — Frontend Integration Guide

For the **Flutter app** (customer / parent / assistant experiences) and the **React + TypeScript admin dashboard**.
This describes the backend as implemented. Where the backend deviates from, or extends, the SRS, it says so ("**Note**").

- Base URL: `/api/v1/` (every path below is relative to it)
- Interactive API explorer (DEBUG only): `/api/docs/`
- Currency: **NPR**. Timezone of the platform: **Asia/Kathmandu**.
- Backend source of each module: `apps/<module>/` (`models.py`, `usecases.py`, `views.py`, `urls.py`).
- **Companion files** in [`docs/frontend/`](frontend/README.md): real request/response examples, TypeScript types + API client, Flutter notes.

---

## 0. Contents

1. [Conventions](#1-conventions) — envelope, errors, pagination, dates, money, uploads
2. [Authentication](#2-authentication)
3. [Roles & the permission model](#3-roles--the-permission-model) — the part that drives which buttons you show
4. [State machines](#4-state-machines) — request, quotation, task, hours, invoice, payment, …
5. [Customer / family app](#5-customer--family-app)
6. [Parent app](#6-parent-app)
7. [Assistant app](#7-assistant-app)
8. [Admin dashboard](#8-admin-dashboard)
9. [Cross-cutting: notifications, files, emergency, support](#9-cross-cutting)
10. [Enumerations](#10-enumerations)
11. [Things the backend deliberately does NOT do](#11-things-the-backend-does-not-do)
12. [Build checklist & screen → endpoint map](#12-screen--endpoint-map)

---

## 1. Conventions

### 1.1 Response envelope

There is **no `data` wrapper**. A successful response body *is* the resource (or the page object). Mutations may add a top-level `message`.

```jsonc
// GET /families/3/        → the object itself
{ "id": 3, "name": "Sharma", "my_role": "owner", "my_permissions": ["view_parent", "..."] }

// POST /requests/{id}/submit/  → object + message
{ "id": 12, "status": "submitted", "message": "Request submitted" }
```

### 1.2 Lists are paginated

Query: `?page=1&page_size=20` (max 100). Response:

```jsonc
{ "links": {"next": null, "previous": null},   // currently always null — use total_pages
  "total_pages": 4, "count": 73, "current_page": 1, "page_size": 20,
  "results": [ ... ] }
```

A few *small, closed* lists return a **bare JSON array** instead: `GET /payments/providers/`, `GET /admin/staff/roles/`,
`GET /admin/tasks/{id}/eligible-assistants/`, `GET /admin/tasks/{id}/locations/`, `GET /admin/reports/`, `GET /notifications/preferences/`.
Each is marked "(array)" below.

Common filters are plain query params (`?status=`, `?parent=`, `?search=` …); each list lists its own.

### 1.3 Errors

Every error is `{ "message": string, "code": number }`. Form validation (HTTP 400) additionally carries field detail:

```jsonc
{ "message": "This field is required.", "code": 400,
  "errors": { "description": ["This field is required."], "preferred_date": ["Date has wrong format…"] } }
```

| Status | Meaning in this API | What the UI should do |
|---|---|---|
| 400 | Validation / bad input / business-rule input error | show `errors` next to fields, else `message` |
| 401 | Not logged in, bad credentials, bad OTP, bad webhook | on a protected call → try refresh once, then go to login |
| 403 | Logged in but **not allowed** (e.g. viewer tries to approve) | show `message`; ideally you hid the button already |
| 404 | Doesn't exist **or you may not know it exists** (other family's parent/task/invoice) | treat as "not found" |
| 409 | State conflict (already approved, overlapping assignment, expired quotation, duplicate) | show `message`, refresh the screen — the world changed |
| 413 | Upload too large | show size limit |
| 429 | Throttled | back off |

> Many access failures are **404 on purpose** (privacy: one family must not learn another family's ids exist). Don't build "access denied" screens on 404.
> `409` messages are written for end users ("This quotation has expired; ask for a new one") — show them as-is.

### 1.4 Dates, times, money

- **Dates** (`preferred_date`, `date_of_birth`): `YYYY-MM-DD`.
  **Note:** the template's global date format (`YYYY/MM/DD`) is *not* used by Mero Sahara endpoints.
- **Date-times**: ISO-8601 **with offset** (e.g. `2026-11-27T10:00:00+05:45`). Parse as instants; display in the user's `timezone` (`/auth/me/`). Never construct "naive" timestamps to send.
- **Time of day** (`preferred_time`): `HH:MM:SS`.
- **Money and hours are JSON strings** with 2 decimals: `"1300.00"`, `"2.00"`. Never `parseFloat` for arithmetic; use a decimal lib. Money is **never computed on the client** — display what the server returns.
- **Coordinates**: `latitude`, `longitude` as numbers (WGS84).
- **Durations** you *send* are minutes (`expected_duration_minutes`). Working time is **never** sent by the client (see §7.3).

### 1.5 Uploads

Send `multipart/form-data`. Allowed: **JPEG, PNG, PDF** (checked by file content, not name). Limits: ID documents / receipts / support 8 MB; request, task, emergency attachments 10 MB; images (photos) per server `MAX_IMAGE_UPLOAD_SIZE`.

Files are **private**. Returned `url`s are short-lived signed URLs — fetch them promptly, don't cache or persist them. Identity documents never appear in list payloads: use the dedicated `…/url/` endpoint (each admin access is audited).

### 1.6 Idempotency & retries

- `POST /payments/initiate/` accepts an `idempotency_key` (use one per "Pay" button press; a retry returns the **same** payment, `200` instead of `201`).
- State-changing actions are safe to retry: a second identical call returns `409` rather than doing the thing twice (e.g. approving hours, accepting an invitation).
- Mobile: queue nothing financial offline. Task actions (arrive/start/pause/resume/complete) require connectivity because the **server clock** is the record.

---

## 2. Authentication

JWT: send `Authorization: Bearer <access>`. Access ≈ 15 min, refresh ≈ 7 days (env-configurable). The web admin may alternatively use the template's cookie mode; the Flutter apps should use Bearer.

### 2.1 Endpoints

| Method | Path | Auth | Body → Result |
|---|---|---|---|
| POST | `/auth/signup/` | – | `{user_type: "customer"\|"assistant", full_name, email?, phone_number?, password, preferred_language?} — **assistants must also send `qualifications`, `specialties` and optionally `years_of_experience`** (see §7.1)` → `201 {user, access, refresh, assistant?}` (`assistant` is present for assistant signups: id, verification_status, qualifications, years_of_experience, specialties, specialty_tags). Sends a verification OTP. At least one of email/phone required. |
| POST | `/auth/login/` | – | `{identifier, password, device_name?, platform?}` — `identifier` = email **or** phone → `{user, access, refresh}` |
| POST | `/auth/otp/send/` | – | `{identifier, purpose: "verify"\|"login"\|"password_reset"}` → always `200` (no account enumeration) |
| POST | `/auth/otp/verify/` | – | `{identifier, code, purpose, device_name?, platform?}` — `purpose:"login"` returns `{user, access, refresh}`; `"verify"` marks phone/email verified and returns `user` |
| POST | `/auth/password/reset/` | – | `{identifier}` → `200` always |
| POST | `/auth/password/reset/confirm/` | – | `{identifier, code, new_password}` → all sessions revoked; log in again |
| POST | `/auth/parent/activate/` | – | `{identifier, code, password?}` → `{user, access, refresh}` — **parent's first login** (see §6) |
| POST | `/auth/token/refresh/` | – | `{refresh}` → `{access}` (template endpoint, unchanged) |
| GET / PATCH | `/auth/me/` | ✔ | current account; PATCH `{full_name?, preferred_language?, email?, timezone?}` |
| POST | `/auth/session/logout/` | ✔ | `{refresh}` → refresh token blacklisted (use this, not the template's `/auth/logout/`) |
| POST | `/auth/password/change/` | ✔ | `{old_password, new_password}` |
| POST | `/auth/deactivate/` | ✔ | `{password}` → account deactivated, sessions revoked |
| GET | `/auth/sessions/` | ✔ | devices/sessions list `[{id, device_name, platform, ip_address, created_at}]` |
| DELETE | `/auth/sessions/{id}/` | ✔ | revoke one device |

**Note:** the SRS lists `/auth/register/`, `/auth/logout/`, `/auth/password/reset/…`. The template already owns `/auth/register/` and `/auth/logout/` (legacy generic user flows), so Mero Sahara registration is **`/auth/signup/`** and token revocation is **`/auth/session/logout/`**. Don't use the template's `/auth/register/`, `/auth/token/login/`, `/auth/cookie/*`, `/auth/forgot-password/` from the apps.

### 2.2 The `user` object (login/signup/`/auth/me/`)

```jsonc
{ "id": 14, "user_type": "customer",          // customer | parent | assistant | admin
  "full_name": "Asha Sharma", "email": "a@x.com", "phone_number": "+9779801234567",
  "is_phone_verified": true, "is_email_verified": false,
  "preferred_language": "ne",                  // en | ne
  "timezone": "Asia/Kathmandu", "profile_photo": null,
  "is_staff_account": false,
  "permissions": [],                           // admin only: dashboard permission codes (see §3.3)
  "created_at": "…" }
```

**Role routing after login:** switch on `user_type` → customer shell / parent shell / assistant shell / (admin → dashboard, web only).

### 2.3 Phone numbers

International numbers are supported. Send E.164 (`+14155550123`). A bare Nepali mobile (`9801234567` or `09801234567`) is accepted and normalized to `+977…`. Always display `phone_number` as returned.

### 2.4 OTP behaviour

6 digits, valid 5 min, 5 wrong attempts burn the code, resend cooldown 60 s (a too-early resend is `400`), 10 codes/day/identifier. A wrong/expired/used code is always the same `401 "Invalid or expired code"`.

### 2.5 Screens → endpoints (SRS 9.1 #1-5)

Splash/onboarding (local) → Registration `signup` → OTP verification `otp/verify` (purpose `verify`) → Login `login` → "Forgot password" `password/reset` → `password/reset/confirm`.
After signup the user already holds tokens; gate sensitive actions on `is_phone_verified || is_email_verified` and prompt for OTP.

---

## 3. Roles & the permission model

### 3.1 The four account types

`customer` (family members), `parent`, `assistant`, `admin`. One account has exactly one type. A customer can belong to many families.

### 3.2 Family roles and permission codes (customer app)

Authorization is **permission-based**. A family role only supplies *defaults*; each member may have per-permission overrides. **Never branch UI on role name — branch on permission codes.**

Every family/parent payload tells you what the caller may do:
- `GET /families/{id}/` → `my_role`, `my_permissions`
- `GET /parents/{id}/` → `my_permissions` (union across all the caller's routes to that parent, including a parent's own login)

Permission codes: `view_parent, edit_parent, invite_members, request_services, view_quotations, approve_quotations, make_payments, view_tasks, manage_permissions, manage_parent_access, confirm_hours, view_invoices`
(parent-login-only: `confirm_arrival, confirm_completion`).

Defaults (**"Configurable" in the SRS = off by default, can be switched on per member**):

| Permission | Owner | Administrator | Request Manager | Viewer |
|---|---|---|---|---|
| view_parent, view_quotations, view_tasks | ✔ | ✔ | ✔ | ✔ |
| edit_parent | ✔ | ✔ | cfg | – |
| invite_members | ✔ | ✔ | – | – |
| request_services | ✔ | ✔ | ✔ | – |
| approve_quotations | ✔ | ✔ | cfg | – |
| make_payments | ✔ | cfg | cfg | – |
| manage_permissions | ✔ | cfg | – | – |
| manage_parent_access\*, confirm_hours\*, view_invoices\* | ✔ | ✔ | confirm_hours ✔, view_invoices ✔ | – |

\* not in the SRS table; added because flows described elsewhere in the SRS need them.

`GET /families/permission-catalog/` returns these defaults so you can render the permission editor without hard-coding.

Rules the backend enforces (surface the messages, don't re-implement):
- Owner can't be edited/removed; nobody edits their own permissions; you can't grant a permission you don't hold; only the owner creates/changes administrators.
- Removed members lose access **immediately** (their next call is `404`).

### 3.3 Parent login permissions

A parent's own login gets rights **only** from explicit flags set by a family member (§6): `can_request_services, can_view_tasks, can_confirm_arrival, can_confirm_completion, can_approve_quotations, can_make_payments`. Defaults: view tasks ✔, confirm arrival ✔, confirm completion ✔; **request services ✘, approve quotations ✘, make payments ✘**. A parent may be allowed to request without being allowed to approve or pay (SRS §4.4).

### 3.4 Admin dashboard permissions

Admin roles are Django Groups (configurable). `user.permissions` from `/auth/me/` lists the codes the user holds — **use it only to hide menu items; the server enforces every call (403)**.

| Code | Gates |
|---|---|
| `view_dashboard` | `/admin/dashboard/` |
| `manage_customers` | `/admin/accounts/`, `/admin/families/`, `/admin/parents/` |
| `manage_assistants` | assistant verification, documents, edit skills/areas |
| `manage_assistant_rates` | `/admin/assistants/{id}/rates/` |
| `manage_services`, `manage_pricing` | catalog / platform rates & billing settings |
| `manage_requests` | request review, quotations, convert to task |
| `manage_tasks` | assignment, scheduling, task monitoring, disputes |
| `manage_attendance` | working-hours review/approval |
| `manage_expenses` | expense approve/reject, categories |
| `manage_compensation`, `manage_payouts` | compensation view, payouts |
| `manage_invoices`, `manage_payments`, `manage_refunds` | finance |
| `manage_support`, `manage_emergencies`, `manage_reviews` | service desk |
| `view_reports` | reports & exports |
| `manage_staff`, `view_audit_logs`, `manage_settings` | admin users, audit log, settings |

Seeded roles (editable): Super Administrator, Operations Manager, Assistant Verification Officer, Service Manager, Finance Officer, Customer Support Agent. Superusers pass everything.

---

## 4. State machines

Render status chips from these; drive buttons from the "next actions" columns. Illegal jumps return `409`.

### 4.1 Service request (`status`)

`draft → submitted → under_review → (clarification_required ↔ submitted) → quotation_prepared → awaiting_approval → approved → converted_to_task`
Open job board (§4.1a): `draft → open → approved → converted_to_task` (or `open → under_review` when staff step in).
Terminal: `rejected`, `cancelled`, `converted_to_task`.

| Status | Who acts | Actions |
|---|---|---|
| draft | requester | `PATCH`, `POST …/submit/`, `POST …/cancel/` |
| submitted | admin | review / clarify / reject / quote |
| clarification_required | requester | edit via `PATCH` then `…/submit/` again (admin's question is in `status_note`) |
| quotation_prepared / awaiting_approval | family/parent | `approve-quotation` / `reject-quotation` (only `awaiting_approval` is decidable) |
| approved | admin | `convert-to-task` |
| *quotation rejected by customer* | – | request goes back to `under_review`; admin revises → new version |

`events[]` on a request detail = who did what/when (show as an activity log).

### 4.1a Open job board (family-priced requests)

A submitted request that has a price goes to `open` instead of `submitted`: matching assistants can take it without a staff quotation.

- **Price.** `suggested_amount` = catalog hourly rate × `expected_duration_minutes` (null when the service has no rate). The family sends `offered_amount` on create (omit it to use the suggestion). Amounts are the service price for the whole job, before tax and expenses. With no rate *and* no offer, the request goes to `submitted` and staff quote it as before.
- **Who sees it.** Verified assistants who are not unavailable/suspended, have no schedule clash, have the service's category skill (if any verified assistant has it) and, when areas have boundaries, cover the request's pin.
- **Taking it.** `POST /assistant/open-requests/{id}/accept/` → the backend writes an approved quotation (rate = agreed amount ÷ expected hours), creates the task and assigns it already `accepted`. Invoices then bill approved hours × that rate. The first assistant wins; others get `404`/`409`.
- **Asking for more.** `POST /assistant/open-requests/{id}/counter/ {amount, note?}` — must be above the offer and at most `max_counter_offer_percent` (platform setting, default 10%) above it. One pending per assistant (a new one replaces it). The family decides; others can still take the original price meanwhile.
- **Staff.** `POST /admin/requests/{id}/review/` (or quoting) pulls an open request into the quotation path; pending counters expire.

| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/requests/estimate/?service=&minutes=` | family | `{suggested_amount, hourly_rate, tax_rate_percent, max_counter_offer_percent, currency}` |
| POST | `/requests/{id}/offer/` | family (`request_services` or `approve_quotations`) | `{amount}` — change the price while `open` |
| POST | `/requests/{id}/offers/{offer_id}/accept/` | family (`approve_quotations`) | creates the task for that assistant at their price |
| POST | `/requests/{id}/offers/{offer_id}/decline/` | family (`approve_quotations`) | `{reason?}`; the job stays open |
| GET | `/assistant/open-requests/` | assistant | matching open jobs (no family details); each has `offered_amount`, `max_counter_amount`, `my_offer` |
| GET | `/assistant/open-requests/{id}/` | assistant | `404` when it is no longer available to them |
| POST | `/assistant/open-requests/{id}/accept/` | assistant | → `{task_id}` |
| POST | `/assistant/open-requests/{id}/counter/` | assistant | `{amount, note?}` |
| POST | `/assistant/open-requests/{id}/withdraw/` | assistant | withdraw a pending counter |

Request payloads add `suggested_amount`, `offered_amount`, `agreed_amount` and `offers[]` (`{id, assistant, assistant_name, assistant_experience, amount, note, status: pending|accepted|declined|withdrawn|expired}`). The dashboard KPI adds `open_job_requests`.

### 4.2 Quotation (`status`)

`draft → sent → approved | rejected | expired | superseded`.
Exactly **one live** quotation per request; each revision is a new `version` and supersedes the previous. Show `valid_until` countdown; after it passes, approving returns `409 "expired"` (and the request reverts to review).
Show the breakdown: `estimated_hours × hourly_service_rate = estimated_service_amount`, `+ estimated_expenses + additional_charges (additional_charges_note) + estimated_tax = estimated_total`.
`approvals[]` records approver, parent-or-family, version, amount, comments, time.

### 4.3 Task (`status`)

```
awaiting_assignment → assigned → accepted ⇄ scheduled → in_progress ⇄ paused
   ↑                      │decline/reassign        │
   └──────────────────────┘             awaiting_completion_review → completed
 any pre-work state → cancelled                                    ↘ disputed → completed|cancelled
```

| Status | Assistant actions | Family / parent | Admin |
|---|---|---|---|
| assigned | `acknowledge`, `decline` | – | reassign |
| accepted / scheduled | `arrive`, `start` | `confirm-arrival` (parent), cancel | reassign, schedule, cancel |
| in_progress | `pause`, `complete`, upload evidence, expenses | – | cancel |
| paused | `resume`, `complete` | – | cancel |
| awaiting_completion_review | submit hours (auto with complete) | `confirm` (completion), `dispute` | approve hours, complete, dispute |
| completed | – | review, complaint | – |

`events[]` (`GET /tasks/{id}/events/`) is the audit-grade history: type, actor, previous/new status, note, optional attachment.

### 4.4 Assistant verification (`verification_status`)

`draft → submitted → under_review → verified | rejected | additional_info_required`; `verified ↔ suspended`; any → `deactivated`.
`availability_status`: `available, busy, on_break, unavailable` are assistant-settable (only when verified); `assigned` and `suspended` are **system-set**.

### 4.5 Working hours (`WorkingHoursApproval.status`)

`submitted → approved`. Optional confirmation mode (platform setting `hours_confirmation`): `awaiting_confirmation → confirmed → approved`. Also `returned` (admin sent back), `disputed`.
**Which workflow is active is an open business decision** — read `GET /admin/settings/platform/` (`hours_confirmation`: `admin_only | parent | customer`) or just react to the `status` you receive. The confirm endpoint returns `409 "Hours confirmation is not enabled"` in `admin_only` mode, so only show "Confirm hours" when the hours status is `awaiting_confirmation`.

### 4.6 Invoice (`status`)

`invoice_generated → payment_pending → partially_paid → paid`; also `overdue`, `refund_requested`, `refunded`, `disputed`.
Invoices are generated **automatically** once hours are approved *and* all expenses are reviewed.

### 4.7 Payment (`status`)

`pending → succeeded | failed | cancelled`. A payment can never leave a terminal state. **`succeeded` is only ever set by the server after asking the payment provider** — see §5.7.

### 4.8 Compensation / payout

Compensation: `payable → partially_paid → paid` (created already `payable`, the moment hours are approved).
Payout: `pending → paid | failed | cancelled`.

### 4.9 Others

Support ticket: `open, in_progress, waiting_on_user, resolved, closed`. Emergency: `reported, acknowledged, in_progress, resolved, closed`. Complaint: `open, under_review, resolved, dismissed`. Invitation: `pending, accepted, rejected, revoked, expired`.

---

## 5. Customer / family app

### 5.1 Families & members (SRS 9.1 #7, #11-13)

| Method | Path | Notes |
|---|---|---|
| GET / POST | `/families/` | list mine / create `{name}` (creator becomes owner) |
| GET / PATCH | `/families/{id}/` | `my_role`, `my_permissions`, `member_count`; PATCH `{name}` needs `edit_parent` |
| GET | `/families/permission-catalog/` | role defaults + codes + `assignable_by_owner/others` |
| GET | `/families/{id}/members/` | `[{id, user_id, full_name, email, phone_number, role, status, permissions[], overrides{}}]` |
| PATCH | `/families/{id}/members/{member_id}/permissions/` | `{role?: "administrator"\|"request_manager"\|"viewer", permissions?: {code: true\|false\|null}}` — `null` clears an override back to the role default. Needs `manage_permissions`. |
| DELETE | `/families/{id}/members/{member_id}/` | remove a member, or **leave** (member id = yours). Owner can't leave. |

### 5.2 Invitations (SRS 11.2)

| Method | Path | Notes |
|---|---|---|
| POST | `/families/{id}/invitations/` | `{email?, phone_number?, role, permissions?: {code: bool}}` → `201` incl. **`token` and `link` (shown once; not retrievable later)**. Also emailed/SMS'd. Needs `invite_members`. |
| GET | `/families/{id}/invitations/` | history (`?status=`) |
| GET | `/families/invitations/` | pending invitations addressed to **me** (matched by my *verified* email/phone) — show as an inbox |
| GET | `/families/invitations/preview/?token=…` | what am I accepting (family name, inviter, role) |
| POST | `/families/invitations/accept/` | `{token}` → membership. Caller must be logged in **and** have verified the invited email/phone, else `403`. |
| POST | `/families/invitations/reject/` | `{token}` |
| POST | `/families/invitations/{id}/revoke/` | inviter side |
| POST | `/families/invitations/{id}/resend/` | issues a **new token** (old link dies), re-sends; returns new `token`/`link` |

Deep link: the emailed link is `{INVITATION_LINK_BASE}?token=…` (configurable). Handle it in-app: if logged out → login/signup → verify → `accept`. Links expire (default 72 h; `409` if expired/revoked/used).

### 5.3 Parents (SRS 9.1 #8-10)

| Method | Path | Notes |
|---|---|---|
| GET | `/parents/` | accessible parents; `?family=`, `?search=` |
| POST | `/parents/` | body below. Needs `edit_parent` in `family_id`. |
| GET / PATCH | `/parents/{id}/` | PATCH needs `edit_parent`; `clear_location: true` removes stored coordinates |
| GET | `/parents/{id}/family-members/` | who else has access via their families |
| POST | `/parents/{id}/families/` | `{family_id, relationship?}` link this parent into another family you own/administer |
| GET / POST / PATCH / DELETE | `/parents/{id}/emergency-contacts/[{cid}/]` | `{name, relationship?, phone_number, priority}` |
| GET | `/parents/{id}/tasks/` | task history |
| GET | `/parents/{id}/timeline/` | care timeline (§5.9) |

Parent create/update body: `family_id` (create), `relationship?`, `full_name`, `date_of_birth?`, `gender? (male|female|other)`, `phone_number?`, `email?`, `profile_photo?` (file), `address?`, `latitude?`, `longitude?` (only if the parent consented), `preferred_language? (en|ne)`, `accessibility_needs?`, `assistance_notes?`.
Collect only what's needed; location is optional and explicitly consented.

### 5.4 Giving a parent their own login (SRS 4.1, 4.4)

`GET/POST /parents/{id}/access/` and `PATCH/DELETE /parents/{id}/access/{access_id}/` (needs `manage_parent_access`).

```jsonc
POST /parents/7/access/
{ "phone_number": "9822222222", "full_name": "Mother Sharma",
  "can_request_services": true, "can_view_tasks": true,
  "can_confirm_arrival": true, "can_confirm_completion": true,
  "can_approve_quotations": false, "can_make_payments": false }
```

UI: a "Give mother access to the app" screen with those six switches (financial ones off by default, with a clear warning when turned on). The parent is sent an OTP by SMS and activates via §6.1.
`PATCH` toggles flags any time; `DELETE` revokes immediately.

### 5.5 Service catalog, requests, quotations (SRS 9.1 #14-20)

Catalog (read-only, authenticated):
`GET /services/categories/`, `GET /services/?category=&search=`, `GET /services/{id}/` (includes `current_hourly_rate`, `minimum_duration_minutes`), `GET /services/areas/`.
Names have `name_ne` for Nepali.

> Mero Sahara is a coordination service, not a medical provider. Hospital services are accompaniment/paperwork/errands only — keep the SRS wording in service-detail copy.

Requests:

| Method | Path | Notes |
|---|---|---|
| POST | `/requests/` | create (draft, or `submit: true` to submit immediately) |
| GET | `/requests/` | `?status=&parent=&service=` |
| GET | `/requests/{id}/` | includes `current_quotation`, `events[]`, `task_id` |
| PATCH | `/requests/{id}/` | only `draft` / `clarification_required` |
| POST | `/requests/{id}/submit/` · `/cancel/` `{reason?}` | |
| GET / POST | `/requests/{id}/attachments/` | multipart `file` |
| GET | `/requests/{id}/quotations/` | all versions with approval history |
| POST | `/requests/{id}/approve-quotation/` | `{comments?}` — needs `approve_quotations` |
| POST | `/requests/{id}/reject-quotation/` | `{reason}` (required) |

Create body: `{parent, family?, service, description, preferred_date, preferred_time?, expected_duration_minutes (15–1440, raised to the service minimum), location_address?, latitude?, longitude?, additional_instructions?, emergency_contact_name?, emergency_contact_phone?, submit?}`.
`family` is only needed when the parent belongs to several of *your* families (`400 "family_id is required…"`).
`preferred_date` can't be in the past.

Show/hide:
- "New request" button → `request_services` ∈ `parent.my_permissions`.
- "Approve / Reject quotation" → `approve_quotations` **and** request status `awaiting_approval`.
- A viewer sees requests and quotations (read-only).

### 5.6 Task tracking & completion (SRS 9.1 #21-23)

`GET /tasks/` (`?status=a,b`, `?parent=`, `?active=true`), `GET /tasks/{id}/`, `GET /tasks/{id}/events/`, `GET /tasks/{id}/attachments/` (evidence), `GET /tasks/{id}/expenses/`, `GET /tasks/{id}/working-hours/`.

Task detail (family view) gives: `status`, `assistant_info {id, full_name, phone_number, profile_photo, verification_status, qualifications, years_of_experience, specialty_tags[]}`, schedule, `arrived_at`, `completion_report`, `working_hours {status, calculated_hours, approved_hours}`, `invoice_id`.

Family actions: `POST /tasks/{id}/confirm/` (completion; needs `confirm_hours` or, for a parent login, `confirm_completion`), `POST /tasks/{id}/cancel/ {reason}` (before work starts only), `POST /tasks/{id}/dispute/ {reason}`, `POST /tasks/{id}/working-hours/confirm/ {confirm: bool, comment?}` (only in a confirmation mode, §4.5).

**Privacy:** the assistant's live location is **never** exposed to family apps in the MVP. Don't build a live-map screen.

### 5.7 Invoices & payments (SRS 9.1 #24-26)

Billing is post-completion. The invoice appears by itself (notification `invoice_generated`).

| Method | Path | Notes |
|---|---|---|
| GET | `/invoices/` | `?status=&parent=` — needs `view_invoices` (viewers don't see invoices) |
| GET | `/invoices/{id}/` | line items, totals, `balance_due`, `exceeds_quotation` |
| GET | `/invoices/{id}/download/` | PDF (`application/pdf`) |
| GET | `/tasks/{id}/invoice/` | invoice for a task |
| GET | `/payments/providers/` | (array) enabled providers `[{key, label, manual}]` — render the payment-method list from this |
| POST | `/payments/initiate/` | `{invoice, provider, amount?, payment_method?, idempotency_key?}` → `201` payment (+ `provider_data`). Needs `make_payments`. |
| POST | `/payments/verify/` | `{payment}` → the **server asks the provider** and returns the real status |
| GET | `/payments/`, `/payments/{id}/` | history |
| GET | `/payments/{id}/receipt/` | PDF, only when `succeeded` |
| POST | `/payments/{id}/refund/` | `{reason, amount?}` → refund request |

Invoice maths (display only): `service_amount = approved_hours × hourly_service_rate` (platform rate — *not* the assistant's), + `additional_amount` (disclosed quotation extras, usually 0) + `expense_amount` (**approved expenses only**) + `tax_amount` = `total_amount`. Line items in `line_items[]` (`item_type`: `service | additional_charge | expense`).

Payment flow in the app:
1. User taps Pay → `POST /payments/initiate/` with a fresh `idempotency_key`.
2. Look at `provider_data.type`:
   - `"redirect"` → open `provider_data.url` in an in-app browser/SDK.
   - `"manual"` (bank transfer) → show `provider_data.instructions` and `provider_data.reference`; payment stays `pending` until finance confirms against the bank statement (push notification `payment_received` follows).
3. When the gateway returns the user to the app — **success page or not** — call `POST /payments/verify/`. Trust only the `status` in that response. A client-side "payment successful" redirect proves nothing.
4. If `pending`, poll `GET /payments/{id}/` every few seconds for ~1 min, then tell the user it will update when confirmed.

Partial payments are allowed (`amount` ≤ `balance_due` minus anything in flight). A payment's `failure_reason` is user-readable.

**Note:** the real payment providers (eSewa / Khalti / Fonepay / international) are an unresolved business decision. The backend ships a provider interface plus `bank_transfer` (manual) and a dev-only `mock`. Always build the method picker from `/payments/providers/`; adding a provider later needs no app release for the picker, only for any provider-specific SDK/redirect handling.

### 5.8 Reviews, complaints (SRS 9.1 #28)

- `POST /tasks/{id}/reviews/` `{rating 1-5, service_quality?, professionalism?, punctuality?, feedback?}` — only for `completed` tasks, once per reviewer (`409` otherwise). `GET` lists.
- `POST /tasks/{id}/complaints/` `{category, description, is_dispute?}` — `is_dispute: true` also flips the task to `disputed`. `GET /complaints/`, `GET /complaints/{id}/` — track status & resolution.

### 5.9 Parent care timeline (SRS 4.19, 9.1 #27)

`GET /parents/{id}/timeline/?from=YYYY-MM-DD&to=YYYY-MM-DD&category=<id>&status=<task status>&assistant=<id>` — paginated, newest first:

```jsonc
{ "type": "task|report|expense|family_confirmation|document", "at": "…", "task": 41,
  "title": "Hospital visit", "category": "Healthcare", "status": "completed",
  "assistant": "Asha Helper", "summary": "…" }
```
Use `type` for the icon. Needs `view_tasks`.

### 5.10 Emergency, support, notifications — see §9.

---

## 6. Parent app

Simplified UI: large buttons, Nepali/English toggle, ≤3 taps to ask for help. Same endpoints as §5, filtered by what the parent is allowed.

### 6.1 Activation & login

A family member adds the parent's phone (§5.4). The parent then:
1. `POST /auth/otp/send/ {identifier: "<phone>", purpose: "login"}` → SMS code.
2. `POST /auth/parent/activate/ {identifier, code, password?}` → tokens. (Optionally sets a password; afterwards the parent can use `/auth/login/` or OTP login each time.)
3. Subsequent logins: OTP (`purpose:"login"` via `/auth/otp/verify/`) is the friendliest for elderly users.

Never ask a parent to type an email.

### 6.2 What to show (SRS 9.2, §4.4)

| Parent screen | Endpoint |
|---|---|
| Home | `GET /tasks/?active=true`, `GET /parents/` (first = self), notifications |
| Request help | `POST /requests/` — only if `request_services` ∈ `my_permissions` (else show "ask your family") |
| Quotation status | `GET /requests/{id}/` (`current_quotation`) |
| Approve quotation | `POST …/approve-quotation/` — **only** if `approve_quotations` (default off) |
| Active task / assistant | `GET /tasks/{id}/` → `assistant_info` |
| Confirm arrival | `POST /tasks/{id}/confirm-arrival/` once `arrived_at` is set |
| Confirm completion | `POST /tasks/{id}/confirm/` |
| History | `GET /parents/{id}/tasks/` |
| Support | `POST /support/tickets/` |
| Emergency | `POST /emergencies/` (§9.2) |

Parent logins **can't** see invoices/payments unless `can_make_payments` was granted — don't render a money tab otherwise (the call would return an empty list / `404`).

---

## 7. Assistant app

### 7.1 Onboarding (SRS 9.3 #1-4)

**Qualifications and specialties are collected at account creation** so requests can later be routed to the right people.

1. `POST /auth/signup/` for an assistant:
   ```jsonc
   { "user_type": "assistant", "full_name": "Sita Helper", "phone_number": "9811122233", "password": "…",
     "qualifications": "SLC; first-aid certificate; 3 years caring for elderly",   // required, free text (≤ 3000 chars)
     "years_of_experience": 4,                                                       // optional, 0–70
     "specialties": ["Hospital visits", "Elderly care"] }                            // required; list OR "a, b, c"
   ```
   Missing/blank `qualifications` or `specialties` → `400` with `errors: {qualifications: […], specialties: […]}`. The assistant profile is created by signup (no separate `register` call needed; `POST /assistants/register/` is still safe to call — it's idempotent). Customers who send these fields have them ignored.
   **Specialty tags** are stored as one normalized text field (`"hospital visits, elderly care"`: lower-case, de-duplicated, ≤ 20 tags, ≤ 40 chars each) but the API returns both forms: `specialties` (string) and `specialty_tags` (array). Send either form; render the array.
2. Verify OTP, then `PATCH /assistants/profile/` (multipart if sending `profile_photo`): `qualifications, years_of_experience, specialties, bio, address, latitude, longitude, service_areas:[ids], skills:[{category, proficiency_level 1-5}], emergency_contact_name/phone/relationship, payout_method, payout_account_name/number, payout_bank_name`.
   Service areas: `GET /services/areas/`; skills use service categories: `GET /services/categories/`. Suggest tags from `GET /services/` (`specialty_tags` on each service) so assistants use the vocabulary operations matches on, but allow free text.
3. `POST /assistants/documents/` multipart `{document_type, file}` (`citizenship | passport | driving_license | police_clearance | certificate | other`). Use `certificate` for qualification proofs. `GET /assistants/documents/` lists status only; `DELETE /assistants/documents/{id}/` (not approved ones); `GET …/{id}/url/` signed link to *your own* file.
4. `GET /assistants/profile/` → `missing_for_submission: ["qualifications", "at least one specialty tag", "profile photo", …]` — drive a checklist UI from it.
5. `POST /assistants/submit/` → `submitted` (`400 "Profile incomplete. Missing: …"` otherwise).
6. `GET /assistants/verification/` → `{verification_status, status_note, documents[], history[], missing_for_submission}` — the "Verification status" screen. If `additional_info_required`, show `status_note` and let them upload and re-submit.

A document upload is **not** proof of identity or of qualifications; admin verification is. Don't show assistants as "verified" anywhere until `verification_status == "verified"`.

### 7.2 Availability (SRS 9.3 #6)

`GET/PATCH /assistants/availability/` — `{status?: available|busy|on_break|unavailable, slots?: [{weekday 0-6 (Mon=0), start_time, end_time}]}` (slots replace the whole set). Only verified assistants may change `status` (`403` otherwise). `assigned` is set by the system while they have an active task.

### 7.3 Tasks (SRS 9.3 #7-17)

Lists/details: `GET /assistant/tasks/` (same as `GET /tasks/`; `?status=assigned,accepted`) and `GET /assistant/tasks/{id}/`. The assistant's task payload adds: `parent_phone, parent_address, accessibility_needs, assistance_notes, description, additional_instructions, latitude, longitude, emergency_contacts[], pending_assignment`.

| Action | Call | Result / rules |
|---|---|---|
| Accept | `POST /assistant/tasks/{id}/acknowledge/` | `assigned → accepted`. `409` if it now overlaps another job or you were suspended. |
| Decline | `POST /assistant/tasks/{id}/decline/ {reason}` | reason required; back to the admin queue |
| Arrived | `POST /tasks/{id}/arrive/ {latitude?, longitude?}` | notifies family |
| Start | `POST /tasks/{id}/start/ {latitude?, longitude?}` | opens a work session. `409 "You already have an active task"` if one is in progress/paused |
| Pause (break) | `POST /tasks/{id}/pause/ {reason?}` | break time is **not** paid/billed |
| Resume | `POST /tasks/{id}/resume/` | |
| Complete | `POST /tasks/{id}/complete/ {report, submit_hours?: true, latitude?, longitude?}` | `report` required; closes the session; submits hours |
| Evidence | `POST /tasks/{id}/attachments/` multipart `{file, attachment_type: evidence\|report\|document, description?}` | allowed from `accepted` to `awaiting_completion_review` |
| Expense | `POST /tasks/{id}/expenses/` multipart `{category, description, amount, receipt?}` | only while `in_progress/paused/awaiting_completion_review` and **before the invoice exists** — submit expenses *before* completing. Categories: `GET /expenses/categories/` |

**Time is server-side.** There is no field for start/end time or duration — never send one. The timer UI is cosmetic; the authoritative figure comes from `GET /tasks/{id}/working-hours/` → `recorded_seconds` / `estimated_billable_hours`. Rounding/minimum-billable rules are platform settings (undecided), so don't compute billable time yourself.

Advanced attendance (optional): `POST /tasks/{id}/work-sessions/start/`, `POST /tasks/{id}/work-sessions/{sid}/end/` (leave and come back), `POST /work-sessions/{sid}/breaks/start/` `{reason?}`, `POST /work-sessions/{sid}/breaks/{bid}/end/`, `GET /tasks/{id}/work-sessions/`. The simple pause/resume calls above are the recommended path.

Hours: `GET /tasks/{id}/working-hours/` → `{approval, recorded_seconds, estimated_billable_hours}`; `POST /tasks/{id}/working-hours/submit/ {note?}` (only needed if you completed with `submit_hours:false`, or after admin `returned` them). Show status chips from §4.5.

**Location:** collected only at arrive/start/complete if you send coordinates, and visible only to operations staff. Show an explicit consent/disclosure screen before the first send; coordinates are optional — the flows work without them. Do **not** run background tracking in the MVP.

### 7.3a Live trip & reminders

| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/tasks/{id}/start-trip/` | assistant | `{latitude, longitude}` — task must be `accepted`/`scheduled` and not arrived; notifies the family |
| POST | `/tasks/{id}/location/` | assistant | `{latitude, longitude}` while on the way (samples < 5 s apart are ignored); `409` before the trip or after arrival |
| GET | `/tasks/{id}/tracking/` | family (`view_tasks`), parent, assistant | `{phase: not_started\|on_the_way\|arrived\|closed, latest{latitude,longitude,recorded_at}\|null, destination, distance_m, eta_minutes (straight-line estimate), assistant{full_name, phone_number}}` |

`trip_started_at` is on task payloads. Arrival (`/arrive/`) ends sharing. Poll `tracking` every ~8 s while the map is open.
Reminders: a periodic job (every minute) notifies the assistant and the family 60, 30 and 10 minutes before `scheduled_start`, each once; a task created late gets only the nearest one.
Requests for today must have a `preferred_time` later than now (`400` otherwise).

### 7.4 Earnings (SRS 9.3 #19-20)

- `GET /assistant/earnings/` → `{total_earned, total_paid, payout_in_progress, outstanding, currency}`
- `GET /assistant/compensations/` (`?status=`), `GET /assistant/compensations/{id}/` → `approved_hours, hourly_rate, total_amount, effective_amount (after adjustments), paid_amount, outstanding_amount, status, adjustments[]`
- `GET /assistant/payouts/` → payout history

"Payable" ≠ "paid": show `payable` as "Ready for payout" and only `paid` as "Paid". An assistant's earnings **never depend on whether the customer paid** — don't tie the two in the UI.

### 7.5 Other

Notifications, support tickets, emergency reporting (task-scoped: `POST /emergencies/ {task, category:"assistant_safety", description}`) — §9.

---

## 8. Admin dashboard

Standard stack: React + TS, Bearer or cookie auth, route guards from `user.permissions`. Every list supports `?page=&page_size=` and the filters shown.

### 8.1 Dashboard (SRS 5.1)

`GET /admin/dashboard/` → KPI object: `total_customers, total_parents, total_assistants, pending_assistant_verifications, pending_service_requests, pending_quotations, tasks_awaiting_assignment, active_tasks, completed_tasks, cancelled_tasks, disputed_tasks, total_revenue, outstanding_customer_invoices, assistant_compensation_payable, pending_assistant_payouts, open_support_tickets, open_emergency_incidents, currency, generated_at`. Poll every 30–60 s for the emergency/support counters.

### 8.2 Customers, families, parents (SRS 5.2)

| Path | Notes |
|---|---|
| `GET /admin/accounts/` | `?user_type=customer\|parent\|assistant&is_active=&search=` |
| `GET /admin/accounts/{user_id}/` | profile, families, recent audit activity |
| `POST /admin/accounts/{user_id}/status/` | `{is_active: bool, reason}` — suspend/reactivate (reason required to suspend; sessions revoked) |
| `GET /admin/families/`, `GET /admin/families/{id}/` | members (with permissions), parents, invitation history |
| `GET /admin/parents/`, `GET /admin/parents/{id}/` | profile, families, parent login access |

### 8.3 Assistants (SRS 5.3, 11.3)

| Path | Notes |
|---|---|
| `GET /admin/assistants/` | `?verification_status=&availability_status=&service_area=&search=&specialty=` — `specialty` is a tag or comma-separated tags; **every** tag must match (substring, case-insensitive) |
| `GET /admin/assistants/{id}/` | profile, documents (status only), verification `history[]`, `current_hourly_rate` |
| `PATCH /admin/assistants/{id}/` | edit skills/areas/profile (same body as assistant profile) |
| `POST /admin/assistants/{id}/documents/{doc_id}/review/` | `{status: approved\|rejected, rejection_reason?}` (reason required to reject) |
| `GET /admin/assistants/{id}/documents/{doc_id}/url/` | signed URL to open the ID in a viewer — **audited**; don't prefetch |
| `POST /admin/assistants/{id}/verify/` | `{decision, note?}` — `decision`: `under_review, verified, rejected, additional_info_required, suspended, deactivated`. `note` required for rejected / additional_info_required / suspended / deactivated. `verified` needs all docs reviewed and ≥1 identity doc approved. Illegal moves → `409` (offer only legal next steps per §4.4). |
| `GET/POST /admin/assistants/{id}/rates/` | needs `manage_assistant_rates`. POST `{hourly_rate, effective_from?}` — closes the previous rate, never edits it |

### 8.4 Services & pricing (SRS 5.4)

Services carry `specialty_tags` (comma-separated keywords, normalized like assistants' tags) — set them so requests route to the right specialists (§8.6).
CRUD (`GET/POST …/`, `GET/PATCH/DELETE …/{id}/`; DELETE = **deactivate**, rows are never removed): `/admin/services/categories/`, `/admin/services/`, `/admin/service-areas/`, `/admin/expense-categories/`.
`GET/POST /admin/services/{id}/rates/` — **customer-facing** hourly rate history `{hourly_rate, effective_from?}` (`manage_pricing`).
> Two different rates, two different screens: *service rate* (what customers pay) here; *assistant rate* (what assistants earn) on the assistant page. Never put them side by side in an editable form.

`GET/PATCH /admin/settings/platform/` — business-policy knobs for the SRS's open decisions: `tax_rate_percent, tax_label, invoice_due_days, quotation_validity_days, minimum_billable_minutes, billing_rounding_minutes, hours_confirmation, invitation_ttl_hours`.

### 8.5 Requests & quotations (SRS 5.5)

`GET /admin/requests/` (`?status=&parent=&search=`), `GET /admin/requests/{id}/`
Actions (each returns the updated request): `POST …/review/`, `…/clarify/ {message}`, `…/reject/ {reason}`, `…/quote/`, `…/convert-to-task/ {scheduled_start?, scheduled_end?}`.
`POST /admin/requests/{id}/quote/`:

```jsonc
{ "estimated_hours": "2.5", "estimated_expenses": "300", "additional_charges": "0",
  "additional_charges_note": "", "valid_days": 7, "conditions": "…", "notes": "…",
  "send": true,                       // false = save draft, send later
  "hourly_service_rate": "600" }      // optional override; needs manage_pricing, else 403. Omit to use the catalog rate.
```
→ `201` quotation (version n+1; previous live version is superseded). `409` if the service has no rate yet or the request already has a task.
`POST /admin/requests/{id}/quotations/{qid}/send/` sends a draft. `GET /admin/requests/{id}/quotations/` = version + approval history; track `valid_until` for expiry (an hourly job expires stale quotations and returns the request to `under_review`).
Convert needs request `approved`; default schedule = preferred date/time + expected duration in Kathmandu time.

### 8.6 Task assignment & monitoring (SRS 5.6)

- `GET /admin/tasks/` (`?status=awaiting_assignment` = the queue; `&assistant=&parent=&from=&to=`), `GET /admin/tasks/{id}/` (incl. `assignments[]` history, `events[]`)
- `GET /admin/tasks/{id}/eligible-assistants/` (array): verified + assignable + no schedule clash, **best match first**. Ranking = specialty-tag match → category skill → inside a service area → lighter workload. Each row: `{id, full_name, phone_number, availability_status, qualifications, years_of_experience, specialty_tags[], specialty_match, matched_tags[], skill_match, area_match (null = unknown), within_availability (null = no slots), open_tasks}`. Highlight `matched_tags` ("matches: hospital visits"); show a warning chip when a hint is `false`. Hints are advisory — the server only hard-enforces verification, availability and schedule clashes.
- `GET /admin/requests/{id}/suggested-assistants/` (array): the **same ranking before a task exists** — use it on the request screen ("Specialists for this request") so staff can see who fits while they quote. When a request is submitted, the staff notification also carries `Suggested: Name (tag), …`.
- Matching keywords come from the service: its admin-editable `specialty_tags` (`PATCH /admin/services/{id}/ {specialty_tags: "hospital, doctor appointments"}`) plus the words in the service and category names.
- `POST /admin/tasks/{id}/assign/ {assistant, note?}` → `409` for unverified/suspended/unavailable assistants or overlaps (message names the clashing task).
- `POST /admin/tasks/{id}/reassign/ {assistant, reason}` (reason required; only before work starts)
- `POST /admin/tasks/{id}/schedule/ {scheduled_start, scheduled_end}`, `…/cancel/ {reason}`, `…/complete/`, `…/dispute/ {reason}`, `…/resolve-dispute/ {outcome: completed|cancelled, note}`
- `GET/POST /admin/tasks/{id}/attachments/`
- `GET /admin/tasks/{id}/locations/` (array) — assistant coordinates (only if the assistant sent any). Every read is audit-logged; show behind a "view location" confirmation. A map-based assignment view is a later enhancement (PostGIS is ready).

### 8.7 Attendance & working hours (SRS 5.7)

- `GET /admin/working-hours/` (`?status=submitted` = the approval queue)
- `GET /admin/tasks/{id}/working-hours/` → `{approval, sessions[ {started_at, ended_at, calculated_duration, breaks[]} ]}` — show the session timeline so the admin sees what was recorded.
- `POST …/working-hours/approve/ {approved_hours?, reason?}` — omit `approved_hours` to accept the calculated figure; a different figure **requires `reason`** and is logged as an adjustment. **Approval is the trigger**: it creates the assistant's payable compensation immediately and, if no expenses are pending, the customer invoice. Errors to surface: `409 "No compensation rate is configured for this assistant…"` (go set one), `409 "These hours are already approved"`.
- `POST …/working-hours/return/ {reason}` — send back to the assistant.
- `POST …/working-hours/adjust/ {new_hours, reason}` — correct *after* approval (blocked once an invoice exists: `409`, use refund/credit instead). Creates adjustment records; the original stays in `adjustments[]`.

### 8.8 Expenses (SRS 5.8)

`GET /admin/expenses/` (`?approval_status=pending&task=&assistant=`), `POST …/{id}/approve/ {notes?}`, `…/{id}/reject/ {reason, notes?}`. Receipts: `receipt_url` (signed). Decisions are final and blocked after the invoice exists. Approving/rejecting the last pending expense may auto-generate the invoice — refresh the task.

### 8.9 Finance (SRS 5.8)

| Area | Endpoints |
|---|---|
| Invoices | `GET /admin/invoices/` (`?status=&customer=&search=`), `GET …/{id}/`, `GET …/{id}/download/` (PDF), `POST /admin/tasks/{id}/invoice/` (force-generate when ready; `409` lists blockers) |
| Payments | `GET /admin/payments/` (`?status=&provider=&invoice=`), `GET …/{id}/`, `POST …/{id}/confirm/ {confirm: bool, transaction_reference, reason?}` (**manual/bank-transfer only**), `POST …/{id}/reverify/` (ask the provider again) |
| Refunds | `GET /admin/refunds/` (`?status=requested`), `POST /admin/refunds/{id}/decide/ {approve, note?, provider_refund_id?}` (note required to reject) |
| Compensation | `GET /admin/compensations/` (`?status=&assistant=`), `GET …/{id}/` — compensation is **already payable** when it appears; there is no separate "approve compensation" step |
| Payouts | `GET /admin/payouts/` (`?payout_status=&assistant=`), `POST /admin/payouts/ {compensation, amount, payment_method, transaction_reference?, notes?, mark_paid?}`, `POST …/{id}/mark-paid/ {transaction_reference?}`, `POST …/{id}/cancel/ {status: cancelled\|failed, notes?}` |

Payouts support **partial** amounts; `409` if the sum would exceed what's owed. A payout can't be marked paid without a `transaction_reference`; references are unique.
Separate money tabs: *Customer receivables* (invoices/payments), *Assistant payables* (compensation/payouts). They're independent by design.

### 8.10 Emergency, support, reviews (SRS 5.1, 4.20–4.22)

- Emergencies: `GET /admin/emergencies/` (`?open=true&status=&category=`), `GET …/{id}/`, `POST …/{id}/actions/ {action_type, description?}` — `action_type`: `acknowledged, contacted_parent, contacted_family, contacted_emergency_services, assistant_dispatched, note, resolved, closed` (description required for resolved/closed). Status follows the action. **Make this queue the most prominent thing in the app**; poll it and badge the nav.
- Support: `GET /admin/support/tickets/` (`?status=&priority=&category=&assigned_to=&unassigned=true`), `GET/PATCH …/{id}/` (`{status?, priority?, assigned_to?, assign_to_me?}`), `POST …/{id}/messages/ {message, internal?, attachment?}` — `internal: true` notes are hidden from the user.
- Reviews & complaints: `GET /admin/reviews/` (`?assistant=&max_rating=`), `GET /admin/complaints/` (`?status=&category=&assistant=`), `POST /admin/complaints/{id}/resolve/ {status: under_review|resolved|dismissed, resolution}` (resolution required to close).

### 8.11 Reports (SRS 5.9)

`GET /admin/reports/` (array of keys) and `GET /admin/reports/{key}/?from=YYYY-MM-DD&to=YYYY-MM-DD&export=json|csv|xlsx|pdf` (default `json`).
**Note:** the parameter is `export`, not `format` — `?format=` is reserved by DRF's content negotiation and answers 404 for csv/xlsx/pdf.
Keys: `service-demand, revenue-by-service, revenue-by-location, task-completion-rate, average-task-duration, assistant-performance, assistant-availability, cancellation-rate, customer-payment-status, compensation-payable, expense-distribution, emergency-incidents, customer-satisfaction`.
JSON shape: `{title, columns: [..], rows: [[..]]}` — render one generic table component for all. Non-JSON formats are file downloads (use `Content-Disposition`). Exports are synchronous and audit-logged; very large date ranges may be slow.

### 8.12 Admin users, roles, audit (SRS 2.4, 10.8)

- `GET/POST /admin/staff/` (`{full_name, email, phone_number?, password (≥10), roles:[names]}`), `PATCH /admin/staff/{user_id}/` (`{roles?, is_active?, full_name?}`), `GET /admin/staff/roles/` (array: `{name, permissions[]}`).
  Fine-grained role editing uses the template's role/permission endpoints (`/roles/`, `/permissions/`, `/user-roles/` — see `docs/RBAC_CLIENT_CONTRACT.md`) with the `accounts.*` permission codes from §3.4.
- `GET /admin/audit-logs/` (`?action=&entity_type=&entity_id=&actor=&from=&to=`) → `{actor, actor_username, action, entity_type, entity_id, old_values, new_values, note, ip_address, created_at}`. Read-only; show a diff view of `old_values`/`new_values`.

---

## 9. Cross-cutting

### 9.1 Notifications (SRS 4.18)

| Path | Notes |
|---|---|
| `GET /notifications/` | `?unread=true`; response adds `unread_count` — drive the badge |
| `POST /notifications/{id}/read/`, `POST /notifications/read-all/` | |
| `GET /notifications/preferences/` (array) / `PUT` `{notification_type, push_enabled, email_enabled, sms_enabled}` | essential types (marked `essential: true`) can't be turned off (`400`) |
| `POST /notifications/devices/ {token, platform}` / `DELETE` `{token}` | register/unregister the **FCM token** on login/logout and whenever FCM rotates it |

Notification: `{id, title, message, notification_type, related_object_type, related_object_id, is_read, created_at}`. Deep-link from `related_object_type` (`ServiceRequest`, `Task`, `Invoice`, `Payment`, `Compensation`, `AssistantPayout`, `EmergencyIncident`, `SupportTicket`, `Family`, `Complaint`) + `related_object_id`. Push payloads mirror this.
Types: `registration_verification, family_invitation, invitation_accepted, request_submitted, request_clarification, quotation_prepared, quotation_decided, assistant_assigned, assignment_accepted, assistant_arrived, task_started, task_paused, task_resumed, task_completed, hours_submitted, hours_approved, invoice_generated, payment_received, compensation_payable, payout_processed, emergency_submitted, support_response, verification_decision, general`.

**Note:** FCM delivery and the SMS gateway are deployment decisions; the backend currently logs push/SMS in dev. The contract above is final, so build against it.

### 9.2 Emergency reporting (SRS 4.20) — copy is mandatory

Show this text, verbatim, on the emergency entry screen **and** the confirmation screen (it's also in every response as `disclaimer`, and at `GET /emergencies/disclaimer/`):

> Mero Sahara provides emergency reporting and coordination, not a guaranteed emergency response service. It does not guarantee immediate or 24/7 assistance. For life-threatening situations, contact local emergency services immediately.

Put a "call local emergency services" affordance next to the form. Don't promise response times anywhere.

`POST /emergencies/` (multipart allowed): `{parent?, task?, category, description, latitude?, longitude?, attachment?}` — `category`: `medical_emergency, parent_unreachable, accident_injury, hospital_admission, assistant_safety, other_urgent`. Give `parent`, or `task` (assistants use `task`; the parent is derived). Location is optional and only sent with the user's explicit OK.
`GET /emergencies/`, `GET /emergencies/{id}/` → incident with `actions[]` (admin follow-up log). Also `POST /parents/{id}/emergency-reports/` (same body, parent preset).
The family is notified immediately; the reporter gets updates as admins act.

### 9.3 Support (SRS 4.22)

`POST /support/tickets/ {category, subject, description, priority?, parent?, task?}`, `GET /support/tickets/` (`?status=`), `GET /support/tickets/{id}/` (messages + `events[]`), `POST …/{id}/messages/ {message, attachment?}` (a reply reopens a resolved ticket), `POST …/{id}/close/`.
Categories: `account, family_access, parent_profile, assistant, service_request, payment, refund, task_dispute, other`.

### 9.4 Localization (SRS 10.7)

Nepali + English. Send/obey `preferred_language` (`PATCH /auth/me/`). Catalog names have `name_ne`. Server error `message`s are **English** — map known conditions to localized strings on the client where it matters (parent app especially), falling back to `message`.

---

## 10. Enumerations

| Field | Values |
|---|---|
| `user_type` | customer, parent, assistant, admin |
| family `role` | owner, administrator, request_manager, viewer |
| request `status` | draft, submitted, open, under_review, clarification_required, quotation_prepared, awaiting_approval, approved, rejected, cancelled, converted_to_task |
| quotation `status` | draft, sent, approved, rejected, superseded, expired |
| task `status` | created, awaiting_assignment, assigned, accepted, scheduled, in_progress, paused, awaiting_completion_review, completed, cancelled, disputed |
| assignment `status` | pending, acknowledged, declined, reassigned, cancelled, completed |
| hours `status` | submitted, awaiting_confirmation, confirmed, returned, approved, disputed |
| expense `approval_status` | pending, approved, rejected |
| compensation `status` | pending_approval, approved, payable, partially_paid, paid, disputed, adjusted |
| payout `payout_status` | pending, paid, failed, cancelled |
| invoice `status` | invoice_generated, payment_pending, partially_paid, paid, overdue, refund_requested, refunded, disputed |
| payment `status` | initiated, pending, succeeded, failed, cancelled |
| refund `status` | requested, processed, rejected |
| assistant `verification_status` | draft, submitted, under_review, additional_info_required, verified, rejected, suspended, deactivated |
| assistant `availability_status` | available, assigned, busy, on_break, unavailable, suspended |
| document `verification_status` | pending, approved, rejected |
| ticket `status` / `priority` | open, in_progress, waiting_on_user, resolved, closed / low, normal, high, urgent |
| emergency `status` | reported, acknowledged, in_progress, resolved, closed |
| complaint `category` | service_quality, conduct, punctuality, billing, safety, other |
| `gender` | male, female, other |

Treat unknown enum values defensively (show the raw string) — new states may be added.

---

## 11. Things the backend deliberately does NOT do

Build with these in mind so you don't wait on features that aren't there:

- **No client-supplied time or duration** — ever. Server timestamps are the only record.
- **Live location is trip-only.** Families see the assistant's position only between `start-trip` and arrival (§7.3a); all other samples are operations-only.
- **No assistant "reviews" visible in lists yet** beyond `GET /tasks/{id}/reviews/`; an assistant rating summary is available server-side but not yet embedded in `assistant_info`.
- **No real payment-gateway adapters** (eSewa/Khalti/Fonepay/international) until the business picks providers — bank transfer + dev mock only.
- **No emergency 24/7 response** — reporting and coordination only.
- **No recurring/scheduled-check-in services, subscriptions, or automatic payouts** (Phase 2/3).
- **No invoice voiding / credit notes** — corrections after invoicing go through refunds (customer) and compensation adjustments (assistant).
- **Open business decisions are configurable, not hard-coded**: pricing, tax, rounding/minimum billable time, who confirms hours, invoice due period, invitation lifetime (see `/admin/settings/platform/`). Cancellation/refund policy, expense limits, payout schedule/method and retention periods have **no enforced policy yet** — don't invent rules in the UI; show server `409`/`400` messages.
- Bikram Sambat dates: not yet; all dates are Gregorian ISO.

---

## 12. Screen → endpoint map

**Customer app (SRS 9.1)**

| # | Screen | Calls |
|---|---|---|
| 3-5 | Register / login / OTP | `auth/signup`, `auth/login`, `auth/otp/*` |
| 6 | Dashboard | `GET /tasks/?active=true`, `GET /requests/?status=awaiting_approval`, `GET /invoices/?status=invoice_generated`, `GET /notifications/` |
| 7 | Family selection | `GET /families/` |
| 8-10 | Parents list / register / profile | `GET/POST /parents/`, `GET/PATCH /parents/{id}/` |
| 11-13 | Members / invite / permissions | `families/{id}/members`, `families/{id}/invitations`, `…/members/{m}/permissions`, `families/permission-catalog` |
| 14-15 | Categories / service details | `services/categories`, `services`, `services/{id}` |
| 16-18 | New request / history / detail | `requests` |
| 19-20 | Quotation details / approval | `requests/{id}/quotations`, `approve-quotation`, `reject-quotation` |
| 21-23 | Task tracking / assistant / completion report | `tasks/{id}`, `tasks/{id}/events`, `tasks/{id}/attachments` |
| 24-26 | Invoice / payment / history | `invoices`, `payments/*` |
| 27 | Care timeline | `parents/{id}/timeline` |
| 28 | Reviews & complaints | `tasks/{id}/reviews`, `tasks/{id}/complaints`, `complaints` |
| 29-30 | Support / emergency | `support/tickets`, `emergencies` |
| 31-32 | Notifications / settings | `notifications/*`, `auth/me`, `auth/sessions`, `auth/deactivate` |

**Parent app (SRS 9.2)**: see §6.2. **Assistant app (SRS 9.3)**: §7. **Admin dashboard modules (SRS 9.4)**: §8 — Login → `auth/login`; Dashboard → `admin/dashboard`; Customers/Parents/Families → §8.2; Assistants/Verification → §8.3; Service catalog / Pricing → §8.4; Requests / Quotations → §8.5; Assignment / Monitoring → §8.6; Attendance / Hours approval → §8.7; Expenses → §8.8; Compensation / Invoices / Payments / Payouts → §8.9; Emergencies / Support / Reviews → §8.10; Reports → §8.11; Users & roles / Audit → §8.12; Settings → §8.4 platform settings.

### Suggested client structure

- One typed API client generated/hand-written per domain, a shared `Page<T>`, `ApiError {message, code, errors?}`, and a `Money = string` alias with a decimal helper.
- A single permission helper: `can(parent.my_permissions, 'approve_quotations')`; never compare role strings.
- Central 401 handler: refresh once with `/auth/token/refresh/`, retry, else log out.
- Central 409 handler: toast `message` and refetch the screen's resource.
- Cache nothing signed (file URLs); cache catalog and permission catalogs freely.
- Test accounts: `python manage.py seed_catalog` loads areas, categories, services and expense categories (no prices — set a service rate in the dashboard before quoting, and an assistant rate before approving hours).
