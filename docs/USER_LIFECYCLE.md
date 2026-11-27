# User Lifecycle

Everything that happens to an account from creation to deletion: registration,
email activation, password change and reset, deactivation, and the admin
escape hatches.

For *how a request authenticates* once an account is usable (cookie vs header
JWT, refresh, session expectations), see [AUTHENTICATION.md](AUTHENTICATION.md).

---

## The journey at a glance

| Stage | Endpoint | Result |
|---|---|---|
| Register | `POST /api/v1/auth/register/` | User created **inactive**, activation email sent |
| Admin invite | `POST /api/v1/users/invite/` | User created **inactive** with no password, invite email sent |
| Set password (invite) | `POST /api/v1/auth/reset-password/<uidb64>/<token>/` | Password set **and** account activated |
| Login before activating | `POST /api/v1/auth/{token,cookie}/login/` | **403** with an actionable message |
| Activate | `GET /api/v1/auth/email-verification/<uidb64>/<token>/` | Account activated, redirect to `LOGIN_URL` |
| Login | `POST /api/v1/auth/{token,cookie}/login/` | Tokens issued |
| Change password | `POST /api/v1/auth/change-password/` | Requires the current password |
| Forgot password | `POST /api/v1/auth/forgot-password/` | Always 200, email only if the address exists |
| Reset password | `POST /api/v1/auth/reset-password/<uidb64>/<token>/` | Password replaced, token consumed |
| Soft delete | `DELETE /api/v1/users/<id>/` | `is_deleted=True`, `is_active=False` — reversible |
| Restore | `POST /api/v1/users/<id>/restore/` | Reversed |
| Hard delete | `DELETE /api/v1/users/<id>/hard-delete/` | Row removed, irreversible, superuser only |

---

## 1. Registration

`POST /api/v1/auth/register/` with `{username, email, password, first_name, last_name}`.

The account is created with **`is_active=False`**. `UserEntity` defaults
`is_active=True` (correct for the read direction, where repositories build
entities from existing rows), so `UserUseCase.create_user` overrides it
explicitly with `dataclasses.replace`. Until the emailed link is opened, the
account exists but cannot log in.

### What the email actually contains

**Only a welcome message and the activation link. No password, ever.**

```
Welcome to {APP_NAME}!
Hello {username},
Thank you for registering with {APP_NAME}!
To complete your registration and activate your account, click below:
  [ Activate Now ]  →  {BACKEND_URL}/api/v1/auth/email-verification/<uidb64>/<token>/
If the button does not work, copy and paste the link into your browser.
```

Source: `templates/email/account_activation.{html,txt}` (both parts rendered —
see §11), extending `templates/email/base.html`. Rendered by
`user/tasks/email.py::send_account_activation_email`, link built in
`user/services/notifications.py::_build_activation_link`.

- **Self-signup:** you chose the password yourself in the form, so there is
  nothing to send you. Correct behaviour — emailing a password back would be
  a security problem.
- **Admin-created user:** a different email and a different flow — see §2.

---

## 2. Admin-created users (invite flow)

`POST /api/v1/users/invite/`, gated by **`user_can_create`**. Takes
`{username, email, first_name, last_name}` — deliberately **no password
field**.

What happens:

1. The account is created **inactive** and saved with an *unusable* password
   (`set_unusable_password`), so no credential exists for it at all.
2. A single-use token is minted and the invitee is emailed a link to
   `SET_PASSWORD_URL/<uidb64>/<token>/`.
3. They choose a password on that page. Completing the form **both sets the
   password and activates the account**, so it's one click, not two.

**No password is ever emailed.** Not a generated one, not a temporary one.
A password sitting in a mailbox is searchable, synced across devices, valid
indefinitely, and in practice rarely changed — and here it isn't necessary,
because the invitee picks their own. The administrator who created the
account never knows it either.

### How activation-on-set-password stays safe

`reset_password` activates the account only when it had **no usable
password** beforehand — which is true exclusively for a never-set-up invited
account. An account an admin deliberately deactivated still has a usable
password, so running "forgot password" on it will **not** reactivate it. That
narrow scope is deliberate: activating on every reset would turn forgot-password
into an un-ban button, reopening the same hole the activation-token fix closed.
Guarded by `user/tests/test_user_invite.py::TestOrdinaryResetDoesNotActivate`.

### If the invite link expires

It's a normal password-reset token, so it obeys
`PASSWORD_RESET_EXPIRY_MINUTES` (default 15). After that the invitee should
use **Forgot password** on the sign-in page, which issues a fresh link and
works identically. An operator can also mint one with
`manage.py activation_token <email> --reset`.

## 3. Activation

`GET /api/v1/auth/email-verification/<uidb64>/<token>/`

- Success → `302` redirect to `settings.LOGIN_URL`.
- Failure → `200` with the plain-text body `Activation link is invalid!`
  (note: not a 4xx).

The token is verified against the user it claims to be for. A forged token, or
a valid token belonging to a *different* user, is rejected.

**Links are single-use for free.** `TokenGenerator._make_hash_value`
(`user/services/token_generator.py`) hashes `user.id + timestamp +
user.is_active`. Activating flips `is_active`, which changes the hash, so
replaying the same link fails.

> **Security note.** Before this was implemented, `activate_user()` decoded the
> uid, confirmed the user existed, and activated **unconditionally** — the
> token was accepted but never checked. Since uids are just base64-encoded
> sequential integers, anyone could iterate them and silently re-activate
> accounts an admin had deliberately deactivated. Regression tests live in
> `user/tests/test_auth_apis.py::TestEmailVerification`.

---

## 4. Login while inactive

Returns **403**, not 401, with an actionable message
(`UserInactiveException`). This is a deliberate exception to the project's
no-enumeration rule — see `user/adapter/serializers/auth_serializers.py`:
the user already knows the account exists, so telling them "verify your
email" is more useful than a generic failure.

Clients should treat **403 on login = "check your email"** and **401 = "wrong
credentials"** as distinct states.

---

## 5. Password change (authenticated)

`POST /api/v1/auth/change-password/` with `{old_password, new_password,
confirm_password}`. Requires the current password; wrong old password → 400.

**No notification email is sent on password change.** If a
"your password was changed" security alert matters for your project, that's
net-new work — nothing in the current code path sends one.

---

## 6. Password reset (unauthenticated)

1. `POST /api/v1/auth/forgot-password/` with `{email}`.
   **Always returns 200 with an identical body**, whether or not the address
   exists — anti-enumeration. A `PasswordResetToken` row is only created for a
   real address.
2. The email contains a link to `RESET_PASSWORD_URL` (a **frontend** page)
   carrying `<uidb64>/<token>/`.
3. `POST /api/v1/auth/reset-password/<uidb64>/<token>/` with
   `{new_password, confirm_password}`.

Validity is enforced two ways: the DB row must exist, and it must be within
`PASSWORD_RESET_EXPIRY_MINUTES` (default 15). The row is **deleted on success**,
so a reset link is strictly single-use.

> **Fixed defect, kept here because the failure mode is easy to reintroduce:**
> the plain-text part used to be derived with `strip_tags(html_message)`, which
> drops `<a href>` and keeps only the link *text* — so plain-text readers got no
> usable URL. Each email now ships a real `.txt` template alongside its `.html`
> (§11). Regression: `user/tests/test_password_reset_email.py` asserts the
> plain-text body contains the full link.

---

## 7. Deactivation and deletion

| Operation | Effect | Reversible | Gate |
|---|---|---|---|
| Soft delete | `is_deleted=True`, `is_active=False` | Yes | `user_can_delete` |
| Restore | Clears both flags | — | `user_can_restore` |
| Hard delete | Deletes `UserProfile` + `User` rows (cascades) | **No** | Superuser only |

Soft-deleted users are excluded from default querysets by `SoftDeleteManager`
and listed via `GET /api/v1/users/deleted/`.

Hard delete is checked with an inline `request.user.is_superuser` test rather
than a permission code, so **no RBAC role can ever be granted it**.

---

## 8. Admin escape hatches

### Django admin (`/admin/`)

**Yes — a superuser can activate any account by hand, in local, dev, and
production alike.** `django.contrib.auth`'s built-in `UserAdmin` is
registered, `is_active` is an editable field, `/admin/` is routed in
`config/urls.py`, and the nginx samples explicitly proxy `/admin/` through to
Django (`deploy/nginx_host/conf.same-domain-*.sample`). Requires a superuser
account (`python manage.py createsuperuser`).

Also registered: `UserProfile` (shows soft-deleted rows too) and `UserRole`.

> Because the admin panel is reachable on the public domain in dev and prod,
> treat superuser credentials as production secrets, and consider IP-allowlisting
> `/admin/` at the edge.

### Management command

For environments where no email is delivered (`SEND_EMAILS=False`, CI, e2e):

```bash
python manage.py activation_token user@example.com             # print the activation link
python manage.py activation_token user@example.com --activate  # activate directly
python manage.py activation_token user@example.com --reset     # print a password-reset link
```

Deliberately a command and not an HTTP endpoint: an endpoint that hands back
activation or reset tokens becomes an account-takeover primitive in any
deployment that misconfigures `DEBUG`, and this boilerplate is inherited by
every downstream project.

---

## 9. Operational notes

- **`SEND_EMAILS=False`** still creates inactive users but sends nothing —
  they can only be activated via the command or Django admin above. Fine for
  CI; a footgun in a real environment.
- **`BACKEND_URL`** must be set correctly per environment. It builds the
  activation link, and unlike `LOGIN_URL` / `FRONTEND_URL` / `RESET_PASSWORD_URL`
  (all frontend URLs) it must point at **this Django service**, because the
  activation link hits a backend endpoint before redirecting onward.
- **Local dev** uses the console email backend, so the whole email — including
  the activation link — prints to the `web` container's stdout.

## 10. Known gaps

| Gap | Impact |
|---|---|
| No "resend activation email" endpoint | A self-registered user who loses the email needs admin help. Invited users can self-serve via **Forgot password** (§2); registered-but-unactivated users cannot, because forgot-password deliberately won't activate them |
| No email on password change | No security alert when a password is rotated (§5) |
| Logout does not revoke tokens | No blacklist app; a captured token stays valid to its natural expiry |
| No bulk invite | One `POST /user-invite/` per user |

---

## 11. Email templates

All account emails extend one branded shell, so a new project restyles every
message by changing environment variables rather than editing templates.

```
templates/email/
├── base.html                  branded shell — blocks: title, preheader,
│                              header, content, footer_note
├── _button.html               shared call-to-action button
├── account_activation.{html,txt}
├── password_reset.{html,txt}
└── account_invite.{html,txt}
```

**Every email ships both parts.** `_send_branded_email` renders the `.html` and
`.txt` templates separately and attaches them with `EmailMultiAlternatives`.
Deriving the text part from the HTML is what broke the reset link (§6).

### Branding is per-project, via env

`common/utils/email_context.py::get_email_branding_context()` supplies:

| Context key | Env var | Used for |
|---|---|---|
| `app_name` | `APP_NAME` | Subject lines, greeting, footer |
| `org_name` | `ORG_NAME` | Footer attribution |
| `logo_url` | `APP_LOGO_URL` | Header image; falls back to `app_name` as text if unset |
| `primary_color` | `PRIMARY_COLOR` | Header band |
| `button_color` | `BUTTON_COLOR` | Call-to-action button |
| `current_year` | — | Footer copyright (`timezone.now().year`) |

None of these have code defaults and none are in `REQUIRED_ENV_VARS`, so an
unset `APP_NAME` renders as `None` in a live email. Set all six per project.

> **Do not add `{% autoescape off %}` to these templates.** An earlier revision
> of `base.html` had it, which meant any user-controlled value reaching an email
> (a username, most obviously) was injected into the HTML unescaped. Regression:
> `user/tests/test_email_templates.py::test_username_is_escaped_in_html`.
