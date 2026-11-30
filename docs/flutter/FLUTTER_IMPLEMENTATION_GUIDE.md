# Mero Sahara — Flutter Implementation Guide

**Audience:** Flutter developers building the Mero Sahara mobile app (Android + iOS): one codebase, three role experiences — **Customer / family member**, **Parent**, **Assistant**.
**Backend:** Django REST API, base path `/api/v1/`. Full API contract and state machines: `docs/FRONTEND_INTEGRATION.md` in the backend repo (this guide links to its sections as *Contract §n*).
**Included code:** the `starter/` package — a typed API layer (client, models, repositories) plus three reusable widgets. It is written in plain Dart (no code generation) so it works immediately; it has **not been compiled** in this environment, so expect to fix small analyzer nits on first `flutter analyze`.

> The admin dashboard is a separate React web app. Admin accounts must not use the mobile app (show "Please use the web dashboard").

---

## 1. What you are building

| Role (`user_type`) | Who | Core jobs |
|---|---|---|
| `customer` | Adult child / spouse / sibling, often abroad | Register parents, invite family, request help, approve quotes, pay, watch progress, read reports, review |
| `parent` | The elderly person | See upcoming help, who is coming, confirm arrival/completion, ask for help (if permitted), report an emergency |
| `assistant` | Local helper | Onboard + verify, set availability, accept jobs, arrive → work → break → finish, log expenses, see earnings |

A user has exactly one `user_type`. After login, route on it.

**Three principles that shape the code**
1. **The server decides.** Permissions, money, time and state transitions are computed by the backend. The app renders what it is told. Never compute money; never send timestamps/durations; never infer permission from a role name.
2. **`409` means "the world changed".** Show the message, refetch the screen.
3. **`404` can mean "not yours".** Don't build "access denied" screens on it.

---

## 2. Setup

```bash
flutter create --org np.com.merosahara mero_sahara_app && cd mero_sahara_app
# copy starter/lib/src -> lib/src ; merge starter/pubspec.yaml dependencies
flutter pub get
```

Dependencies (see `starter/pubspec.yaml`): `dio`, `flutter_secure_storage`, `decimal`, `url_launcher`, `firebase_messaging`, `geolocator`, `intl`. Add your state-management choice (Riverpod / Bloc), `go_router`, `flutter_localizations`.

Environments — pass the base URL at build time, never hard-code:
```bash
flutter run --dart-define=API_BASE=https://staging.api.merosahara.example
```
```dart
const apiBase = String.fromEnvironment('API_BASE', defaultValue: 'http://10.0.2.2:8000'); // Android emulator -> host
```
Android: `android:usesCleartextTraffic="true"` **only** in the debug manifest. iOS: ATS exception for local dev only.

Bootstrapping:
```dart
final app = MeroSahara(baseUrl: apiBase, onLoggedOut: () => router.go('/login'));
// provide `app` through Riverpod/Provider/get_it. Everything else hangs off it:
// app.auth  app.families  app.requests  app.tasks  app.billing  app.assistant  app.common
```

### Suggested structure
```
lib/
  src/            <- starter package (core, models, repos, ui)
  features/
    auth/ customer/ parent/ assistant/ common/
  app.dart  router.dart  l10n/
```

---

## 3. Networking rules (already implemented in `ApiClient`)

| Rule | Where |
|---|---|
| `Authorization: Bearer <access>` on every call | interceptor |
| On 401: refresh **once** (`POST /auth/token/refresh/ {refresh}` → `{access}`), retry, else log out | `ApiClient._refresh`, single-flight |
| Errors become `ApiError(status, message, fieldErrors)` | `ApiError.fromDio` |
| No `data` envelope — bodies are the objects; mutations may add `message` | `getMap/postMap` |
| Pages are `{count,total_pages,current_page,page_size,results}` (`?page=&page_size=`) | `Paged<T>` |
| A few lists are **bare arrays** (e.g. `/payments/providers/`) | `getList` |

Typical error handling in a screen:
```dart
try {
  final req = await app.requests.create(...);
} on ApiError catch (e) {
  if (e.status == 400) form.setErrors(e.fieldErrors);     // {"description": ["This field is required."]}
  else showSnack(e.message);                              // 403/409/…: message is user-readable
}
```
Status meanings: 400 validation · 401 auth (refresh) · 403 not allowed · 404 not found/not yours · 409 conflict/state changed · 413 file too big · 429 throttled.

**Formats**: dates `YYYY-MM-DD`; date-times ISO-8601 *with offset* (`DateTime.parse` handles it; display with `.toLocal()` or the user's `timezone`); money/hours are **strings** → `Decimal`. Show NPR with `NumberFormat.currency(locale: 'en_IN', symbol: 'NPR ')`.

---

## 4. Authentication & onboarding

Repository: `app.auth` (`AuthRepository`). Contract §2.

```
Splash ─▶ token present? ─ yes ─▶ GET /auth/me ─▶ route by user_type
                         └ no ──▶ Onboarding ─▶ Sign up / Log in
```

| Screen | Call |
|---|---|
| Sign up (customer or assistant) | `auth.signup(userType:, fullName:, password:, phoneNumber:/email:)` → already signed in; an OTP was sent |
| Verify OTP | `auth.verifyContact(identifier, code)` |
| Log in | `auth.login(identifier, password, deviceName:, platform:)` — identifier = email **or** phone |
| Forgot password | `auth.sendOtp(id, 'password_reset')` → `auth.resetPassword(id, code, newPassword)` |
| Parent everyday login | `auth.sendOtp(phone, 'login')` → `auth.loginWithOtp(phone, code)` |
| Parent first login | `auth.activateParent(phone, code, password: optional)` |
| Log out | `auth.logout()` (blacklists the refresh token, clears storage) |

Notes
- International numbers: send E.164 (`+14155550123`); a bare Nepali mobile (`98…`) is accepted and normalised to `+977`. Use a country-code picker (default +977) in the phone field.
- OTP: 6 digits, 5-minute life, 5 wrong tries, resend cooldown 60 s (too-early resend → 400). Wrong/expired/used = one generic `401`. Build a resend countdown.
- After signup the user holds tokens. Gate sensitive actions (accepting invitations, payments) on `account.isVerified` and push them to the OTP screen.
- Register the push token right after login (§11) and unregister on logout.
- Persist nothing but the tokens (secure storage). Re-fetch `/auth/me` on cold start.

Role routing (go_router sketch):
```dart
redirect: (ctx, state) {
  final a = ref.read(accountProvider);
  if (a == null) return state.matchedLocation.startsWith('/auth') ? null : '/auth/login';
  return switch (a.userType) {
    'customer'  => state.matchedLocation.startsWith('/c') ? null : '/c',
    'parent'    => state.matchedLocation.startsWith('/p') ? null : '/p',
    'assistant' => state.matchedLocation.startsWith('/a') ? null : '/a',
    _           => '/use-web-dashboard',
  };
}
```

---

## 5. Permissions in the UI

`Parent.myPermissions` is the union of everything the signed-in user may do for that parent (family membership + a parent's own flags). `Family.myPermissions` likewise for family-level actions. Use the helpers in `permissions.dart`:

```dart
if (parent.canRequest)                      FilledButton(... 'Request help')
if (req.canDecideQuotation(parent))         ApproveRejectBar(...)
if (parent.canSeeInvoices)                  InvoicesTab()
if (family.can(P.inviteMembers))            InviteButton()
```
Role defaults (Contract §3.2): Owner everything; Administrator most; Request Manager can request; Viewer read-only; "configurable" = off until the owner switches it on per member. **Never** `if (role == 'owner')`.

Parent logins get **no** financial rights by default: request ✘, approve ✘, pay ✘, view tasks ✔, confirm arrival ✔, confirm completion ✔. Don't render a money tab for them unless `canSeeInvoices`.

---

## 6. Customer / family app

Bottom nav: **Home · Parents · Services · Requests · Notifications · Profile** (SRS 13.1).

### 6.1 Family & parents — `app.families`
| Screen | Calls / notes |
|---|---|
| Family selection | `families()`; remember the last-used family locally |
| Parent list | `parents(family:)` (paginate: `Paged.hasMore`) |
| Add/edit parent | `registerParent({...})` — needs `edit_parent`; fields: `family_id, full_name, date_of_birth (YYYY-MM-DD), gender, phone_number, address, preferred_language, accessibility_needs, assistance_notes`; `latitude/longitude` **only** with the parent's consent |
| Parent profile | `parent(id)`; emergency contacts CRUD on `/parents/{id}/emergency-contacts/` |
| Give parent app access | `grantParentAccess(parentId, phone, canRequest:, canApprove:, canPay:)`. Three switches, financial ones **off** and with a warning when turned on |
| Members & permissions | `members(familyId)`; editor built from `GET /families/permission-catalog/`; save with `updateMember(..., permissions: {code: true/false/null})` (`null` = back to role default) |
| Invite | `invite(familyId, email:, role:, permissions:)` → show/share the returned `link`; the token is **not retrievable again** |
| Invitation inbox | `GET /families/invitations/`; accept/reject with the token (deep link, §6.6) |

Server rules you will surface as messages: owner can't be edited/removed; you can't edit yourself; you can't grant a permission you lack; only the owner creates administrators; a removed member's next call is `404`.

### 6.2 Request help — `app.requests`
1. **Services:** `services(category:, search:)` — show `localizedName(lang)`, minimum duration, `currentHourlyRate` (may be null until a rate is set).
2. **New request form:** parent, service, description, date picker (→ `YYYY-MM-DD`), optional time (`HH:MM:SS`), duration (min = service minimum; the server raises it), address. `create(..., submit: true)`.
   - `family` is only required when the parent belongs to several of the user's families (the API says so with a 400).
   - Date can't be in the past (400 with field error).
3. **Request list/detail:** `list(status:)`, `get(id)` — render `events[]` as an activity log; render `statusNote` (admin's clarification question).
4. **Clarification:** when `status == 'clarification_required'` the user edits (`PATCH /requests/{id}/`) and re-submits (`POST …/submit/`).
5. **Quotation:** `currentQuotation` shows hours × rate + expenses (+ disclosed extras) + tax = total, `validUntil` countdown, conditions/notes. Buttons only when `req.canDecideQuotation(parent)`. `approveQuotation(id)` / `rejectQuotation(id, reason)`. If it has expired the server answers **409** and moves the request back to review — refetch.
6. **Cancel:** `cancel(id)` while no task exists.

Status chips and next actions: Contract §4.1–4.2.

### 6.3 Tracking — `app.tasks`
`list(active: true)` for Home; `get(id)` for detail (`assistantInfo`, schedule, `arrivedAt`, `completionReport`, `workingHours`, `invoiceId`); `events(id)` as a timeline.
Family/parent actions: `confirmCompletion` (needs `confirm_hours`, or `confirm_completion` for a parent), `cancel` (before work starts), `dispute`. Parent login: `confirmArrival` once `arrivedAt != null`.
Hours confirmation is a **configurable** workflow: only show "Confirm hours" when `task.workingHours?.status == 'awaiting_confirmation'` (`POST /tasks/{id}/working-hours/confirm/`).
**Privacy:** the assistant's location is operations-only — don't build a live-map screen.

### 6.4 Invoices & payments — `app.billing`
Invoice appears on its own (push `invoice_generated`). `invoices()`, `invoice(id)`, PDF via `invoicePdf(id)` (save/share bytes). Display the breakdown the server gives; never recompute.
Payment (use `PaymentFlow` from `starter/lib/src/ui/payment_flow.dart`):
```dart
final key = const Uuid().v4();                 // one per button press, kept in screen state
final payment = await PaymentFlow(app.billing).pay(
  invoice, selectedProvider,
  idempotencyKey: key,
  onManualInstructions: (text, ref) => showBankSheet(text, ref),
);
if (payment.succeeded) showReceipt(payment);
else if (payment.status == 'failed') showError(payment.failureReason);
else showPendingNotice();                       // bank transfer / slow gateway: push will follow
```
Why it looks like this: the gateway's own success page proves nothing. Only `POST /payments/verify/` (the backend asks the provider) can mark a payment `succeeded`.
- Build the method picker from `billing.providers()` — the live gateways are still being chosen; today `bank_transfer` is real and `mock` exists only in dev.
- `providerData['type']`: `redirect` → open URL; `manual` → show instructions + reference.
- Partial payments are allowed (`amount` ≤ balance minus in-flight). Retrying with the same `idempotencyKey` returns the same payment.
- Receipt PDF: `GET /payments/{id}/receipt/` (succeeded only). Refund request: `requestRefund(paymentId, reason)`.

### 6.5 Timeline, reviews, support — `app.families`, `app.tasks`, `app.common`
- Care timeline: `timeline(parentId, from:, to:)`; entry `type` picks the icon (`task|report|expense|family_confirmation|document`). Filters: date range, category, status, assistant.
- Review a **completed** task once: `tasks.review(id, rating:, feedback:)`; complaints/disputes via `POST /tasks/{id}/complaints/ {category, description, is_dispute}`.
- Support: `common.createTicket(...)`, thread via `/support/tickets/{id}/`.

### 6.6 Invitation deep links
Emailed links look like `{INVITATION_LINK_BASE}?token=…`. Configure app links (Android App Links / iOS Universal Links, or a custom scheme). Flow: link → if logged out → login/signup → verify OTP → `acceptInvitation(token)`. `403` = signed in as a different/unverified email or phone; `409` = expired/revoked/used (offer "ask for a new link").

---

## 7. Parent app

Design for elderly users (SRS 4.4): 18–20 sp base text, ≥56 dp touch targets, high contrast, ≤3 taps to ask for help, Nepali default, one primary action per screen, confirmation dialogs written as plain sentences. Provide a "text size" setting.

| Screen | Calls |
|---|---|
| Home | `tasks.list(active: true)`; big cards: *Upcoming help*, *Who is coming*, *Ask for help*, *Emergency*, *Call support* |
| Ask for help | only if `parent.canRequest`; else a friendly "Ask your family to arrange this" screen. Service tiles with icons → date/time → send |
| Active task | `tasks.get(id)`; assistant photo/name/phone; **Confirm arrival** (`confirmArrival`) once `arrivedAt` is set; **Confirm completion** (`confirmCompletion`) at `awaiting_completion_review` |
| Quotation approval | only if `canApproveQuotes` (default off) |
| History | `parents/{id}/tasks/` |
| Emergency | §10 |
| Support | `common.createTicket` |

Login: OTP (§4). The parent's own `Parent` is the first item of `families.parents()`.

---

## 8. Assistant app

Bottom nav: **Home · My Tasks · Earnings · Notifications · Profile** (SRS 13.3). Repos: `app.assistant`, `app.tasks`.

### 8.1 Onboarding & verification (SRS 9.3 #1–4)
```
signup step 1 (account) ─▶ signup step 2 "Your work": qualifications + years + specialty tags
  ─▶ signupAssistant(...)  (creates the assistant profile)  ─▶ verify OTP
  ─▶ profile form (photo, address, service areas, skills, emergency contact, payout details)
  ─▶ document upload (ID, certificates) ─▶ checklist from profile.missingForSubmission ─▶ submitForVerification()
  ─▶ Verification status screen (assistant.verification())
```
- **Qualifications and specialties are required at signup** (400 with `errors.qualifications` / `errors.specialties` otherwise). Specialty tags are stored as one normalized text field and returned as `specialty_tags`; they are what operations match service requests against. Full details, code and QA list: [`ASSISTANT_SPECIALIZATION_MOBILE_UPDATE.md`](ASSISTANT_SPECIALIZATION_MOBILE_UPDATE.md). Use `SpecialtyTagsField`.
- Service areas: `GET /services/areas/`; skills use `GET /services/categories/` with `{category, proficiency_level 1–5}`.
- Documents: JPEG/PNG/PDF ≤ 8 MB (validated by content); `uploadDocument(type, path)` (`certificate` for qualification proofs). IDs never come back as URLs in lists. Approved docs can't be deleted.
- Submission is refused (400) with "Missing: …" until complete — render the checklist from `missingForSubmission` (now includes qualifications and a specialty tag).
- Show **Verified** only when `verification_status == 'verified'`; `additional_info_required` → show `status_note`, let them fix and re-submit.

### 8.2 Availability
`setAvailability('available'|'busy'|'on_break'|'unavailable')` — verified assistants only (403 otherwise). `assigned`/`suspended` are system-set; never offer them. Optional weekly slots via `PATCH /assistants/availability/ {slots:[…]}` (Mon = 0).

### 8.3 Task list & detail
`tasks.list(status: 'assigned,accepted,scheduled,in_progress,paused')`. The assistant's `Task` payload also includes `parentPhone`, `parentAddress`, `accessibilityNeeds`, `assistanceNotes`, `description`, coordinates and emergency contacts — show them (with tap-to-call and "open in Maps").

### 8.4 Executing a task — `AssistantTaskActions` widget
The buttons are a pure function of `task.status`:

| status | Buttons |
|---|---|
| `assigned` | Accept · Decline (reason required) |
| `accepted` / `scheduled` | I have arrived · Start work |
| `in_progress` | Take a break · Finish task |
| `paused` | Resume · Finish task |
| `awaiting_completion_review` | read-only: "Waiting for review" + hours status |

Every action returns the updated task: replace state with it.
**Time is server-side.** There is **no** field for start/end/duration anywhere. A local stopwatch is decoration; the authoritative number is `tasks.workingHours(id).recordedSeconds` / `estimatedBillableHours`. Rounding and minimum billable time are platform settings — don't compute billable hours.
`409` examples to show verbatim: *"You already have an active task. Finish it before starting another."*, *"The assistant already has task 12 during this time"*.
Evidence: `uploadEvidence(taskId, path)` (allowed from accepted to review). Expenses: `submitExpense(taskId, category:, description:, amount: '300', receiptPath:)` — categories from `GET /expenses/categories/`; allowed while in progress/paused/awaiting review **and before the invoice exists**, so remind the assistant to enter expenses *before* tapping Finish.
Completion needs a written report (the `onComplete` callback collects it); hours are submitted with it.

**Location:** coordinates on arrive/start/complete are optional and visible to operations only. Show a plain-language consent screen first; only then call `Geolocator.getCurrentPosition()`. **No background tracking** in the MVP. If the user declines, call the same endpoints without coordinates.

### 8.5 Earnings (SRS 9.3 #19–20)
`earnings()` → total / paid / in progress / outstanding; `compensations()`; `GET /assistant/payouts/`.
Wording: `payable` = "Ready for payout", only `paid` = "Paid". Earnings **never** depend on the customer paying — don't imply otherwise.

---

## 9. Notifications — `app.common`
- In-app list: `notifications(unreadOnly:)` returns the page **and** `unread` (badge). `markRead(id)`, `markAllRead()`.
- Preferences: `GET/PUT /notifications/preferences/`; essential types can't be disabled (400).
- Deep links from `type` + `relatedType`/`relatedId`:

| `relatedType` | Open |
|---|---|
| `ServiceRequest` | request detail |
| `Task` | task detail |
| `Invoice` / `Payment` | invoice / payment |
| `Compensation` / `AssistantPayout` | earnings |
| `EmergencyIncident` | emergency detail |
| `SupportTicket` | ticket |
| `Family` | family |

Types worth special UX: `quotation_prepared` (action required), `invoice_generated`, `assistant_assigned` (assistant: accept soon), `emergency_submitted` (high priority), `compensation_payable`, `payout_processed`.

---

## 10. Emergency reporting (mandatory copy)

Everywhere an emergency can be started, render `EmergencyDisclaimer(text: await app.common.emergencyDisclaimer())` — verbatim, plus the "Call local emergency services" button. Never promise response times.
```dart
await app.common.reportEmergency(parent: id, category: 'medical_emergency', description: text, lat: lat, lng: lng);
```
Categories: `medical_emergency, parent_unreachable, accident_injury, hospital_admission, assistant_safety, other_urgent`. Assistants report with `task:` (the parent is derived). Coordinates only with explicit OK. The confirmation screen shows the response's `disclaimer`.

---

## 11. Push notifications (Firebase)

```dart
await Firebase.initializeApp();
final fcm = FirebaseMessaging.instance;
await fcm.requestPermission();                                   // iOS + Android 13
final token = await fcm.getToken();
await app.auth.registerPushToken(token!, Platform.isIOS ? 'ios' : 'android');
fcm.onTokenRefresh.listen((t) => app.auth.registerPushToken(t, platform));
// logout: app.auth.unregisterPushToken(token) BEFORE app.auth.logout()
FirebaseMessaging.onMessage.listen(showInAppBanner);             // foreground
FirebaseMessaging.onMessageOpenedApp.listen(routeFromPayload);   // tap
```
The backend currently logs push in development; FCM credentials are being set up — the contract (token registration, payload ≈ notification object) is final, so build against it.

---

## 12. Localization & accessibility
- English + Nepali via ARB. Persist `preferred_language` (`PATCH /auth/me/`) and apply on login.
- Catalog entries have `name_ne` (`Service.localizedName`).
- Server error `message` is English: map the common 409/403 messages to ARB keys for the parent app, fall back to the server text.
- Dates: Gregorian; Bikram Sambat is a later phase. Always format with `intl` using the user's locale; Nepali digits optional.
- Fonts that support Devanagari (Noto Sans Devanagari); test long Nepali strings for overflow.
- Semantics labels on every icon-only button; contrast ≥ 4.5:1; respect OS text scale.

## 13. Errors, offline, performance
- Wrap every repository call: spinner → data / `ApiError`. A shared `AsyncValue`/`Result` type keeps screens small.
- Retry only idempotent GETs automatically. Never auto-retry POSTs except payments with the same `idempotencyKey`.
- Task actions need connectivity (server clock). If offline, disable the buttons and say why; don't queue.
- Cache catalog and permission catalog; **never cache signed file URLs** (they expire).
- Paginate lists (`page`, `page_size ≤ 100`); infinite scroll with `Paged.hasMore`.
- Images: compress before upload (target < 2 MB); show upload progress via Dio's `onSendProgress`.

## 14. Security
- Tokens only in `flutter_secure_storage`. No secrets in the app. Certificate pinning optional but recommended for production.
- Log out on `401` after refresh failure (already wired via `onLoggedOut`).
- Don't log request bodies in release builds (they include phone numbers, notes).
- Block screenshots on identity-document and payment screens if policy requires (`FLAG_SECURE`).

## 15. Testing
- **Unit:** models against fixture JSON (copy real payloads from the API explorer (`/api/docs/`) or your own staging responses); repositories with a mocked `Dio` adapter; permission helpers.
- **Widget:** `AssistantTaskActions` for every status; quotation bar visibility by permission/status.
- **Integration (against staging):** signup → OTP (read from backend log in dev) → request → admin quotes (web) → approve → assistant executes → invoice → pay with the `mock` provider.
- Dev backend: `PAYMENT_PROVIDERS=bank_transfer,mock`, `SMS_BACKEND=console` (OTP appears in the server log), `python manage.py seed_catalog`, `python manage.py create_staff …`; an admin must set a **service rate** before a quote and an **assistant rate** before hours approval.

## 16. Release checklist
- [ ] `API_BASE` per flavor; no cleartext in release
- [ ] Deep links (invitation) verified on both platforms
- [ ] FCM keys + APNs configured; token register/unregister on login/logout
- [ ] Emergency disclaimer shown verbatim on every entry point; emergency number confirmed with operations
- [ ] Nepali + English complete; large-text mode tested (parent app)
- [ ] Payment flow tested: success, failure, pending (bank), duplicate tap (idempotency), app killed mid-payment (re-verify on resume)
- [ ] Location consent screens; app works with permission denied
- [ ] Play Store / App Store privacy forms (location, files, identity documents, phone number)
- [ ] Crash reporting enabled; no PII in logs

## 17. Known gaps (don't wait for them)
No live location sharing to families (Phase 2); no real eSewa/Khalti/Fonepay adapters yet (provider list is dynamic); no recurring services/subscriptions; no invoice credit notes (corrections = refunds + compensation adjustments); open business policies (cancellation/refund, expense limits, payout schedule) are not enforced — show server messages, don't invent rules.

---

## Appendix A — Endpoint cheat sheet (mobile)

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/signup/ (assistants: + qualifications, specialties) · /auth/login/ · /auth/otp/send/ · /auth/otp/verify/ · /auth/password/reset/ · /auth/password/reset/confirm/ · /auth/parent/activate/ · /auth/token/refresh/ · /auth/session/logout/` · `GET/PATCH /auth/me/` |
| Families | `GET/POST /families/` · `GET/PATCH /families/{id}/` · `GET /families/{id}/members/` · `PATCH …/members/{m}/permissions/` · `DELETE …/members/{m}/` · `GET /families/permission-catalog/` |
| Invitations | `POST/GET /families/{id}/invitations/` · `GET /families/invitations/` · `POST …/accept/ · …/reject/` |
| Parents | `GET/POST /parents/` · `GET/PATCH /parents/{id}/` · `…/access/` · `…/emergency-contacts/` · `…/timeline/` · `…/tasks/` |
| Catalog | `GET /services/categories/ · /services/ · /services/{id}/ · /services/areas/` |
| Requests | `GET/POST /requests/` · `GET/PATCH /requests/{id}/` · `POST …/submit/ · …/cancel/ · …/approve-quotation/ · …/reject-quotation/` · `GET …/quotations/` · `GET/POST …/attachments/` |
| Tasks | `GET /tasks/` · `GET /tasks/{id}/` · `…/events/` · `POST …/confirm-arrival/ · …/confirm/ · …/cancel/ · …/dispute/` |
| Assistant tasks | `POST /assistant/tasks/{id}/acknowledge/ · …/decline/` · `POST /tasks/{id}/arrive/ · start/ · pause/ · resume/ · complete/` · `GET /tasks/{id}/working-hours/` · `POST …/attachments/ · …/expenses/` |
| Assistant profile | `POST /assistants/register/` · `GET/PATCH /assistants/profile/` · `POST /assistants/submit/` · `GET /assistants/verification/` · `GET/POST /assistants/documents/` · `PATCH /assistants/availability/` |
| Earnings | `GET /assistant/earnings/ · /assistant/compensations/ · /assistant/payouts/` |
| Billing | `GET /invoices/ · /invoices/{id}/ · /invoices/{id}/download/` · `GET /payments/providers/` · `POST /payments/initiate/ · /payments/verify/` · `GET /payments/{id}/ · /receipt/` · `POST /payments/{id}/refund/` |
| Reviews | `POST /tasks/{id}/reviews/ · /tasks/{id}/complaints/` · `GET /complaints/` |
| Common | `GET /notifications/` · `POST …/{id}/read/ · /read-all/` · `GET/PUT /notifications/preferences/` · `POST/DELETE /notifications/devices/` · `POST/GET /emergencies/` · `GET /emergencies/disclaimer/` · `POST/GET /support/tickets/` |

## Appendix B — State chips (render from the backend string)
Request: draft, submitted, under_review, clarification_required, quotation_prepared, awaiting_approval, approved, rejected, cancelled, converted_to_task · Task: awaiting_assignment, assigned, accepted, scheduled, in_progress, paused, awaiting_completion_review, completed, cancelled, disputed · Hours: submitted, awaiting_confirmation, confirmed, returned, approved, disputed · Invoice: invoice_generated, payment_pending, partially_paid, paid, overdue, refund_requested, refunded, disputed · Payment: pending, succeeded, failed, cancelled · Compensation: payable, partially_paid, paid.
Always render unknown values as their raw text — new states may appear.
