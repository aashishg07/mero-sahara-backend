# Authentication & Security

How a request proves who it is: the two JWT transports, how they're selected,
token lifetimes and refresh, and the security properties that apply to every
authenticated call.

> **Looking for the account journey?** Registration, email activation,
> password change/reset, deactivation and deletion all live in
> **[USER_LIFECYCLE.md](USER_LIFECYCLE.md)**. This document assumes an account
> already exists and is active.

---

## Table of Contents

- [Overview](#overview)
- [Authentication Methods](#authentication-methods)
- [Both transports are always active](#both-transports-are-always-active)
- [Authentication Flow](#authentication-flow)
- [Password Management](#password-management)
- [Security Features](#security-features)
- [Token Management](#token-management)
- [Email Verification](#email-verification)
- [Security Best Practices](#security-best-practices)

---

## Overview

This application provides comprehensive authentication with:

- **JWT-based authentication** (header and cookie transports, both active)
- **Password management** (forgot, reset, change) — see [USER_LIFECYCLE.md](USER_LIFECYCLE.md)
- **Security features** (enumeration protection, strong passwords)
- **Clean Architecture** implementation

### What to expect as a client

| Situation | Response |
|---|---|
| Valid credentials | `200` + tokens (body or cookies, depending on the endpoint) |
| Wrong username or password | `401`, deliberately generic — never says which was wrong |
| Correct credentials, account not yet activated | **`403`** with an actionable "verify your email" message |
| Valid token, missing permission | `403` "Insufficient permissions" |
| No/expired credentials on a protected endpoint | `401` |

The 401-vs-403 split on login matters: **403 means "check your email"**, not
"wrong password". See [USER_LIFECYCLE.md](USER_LIFECYCLE.md#4-login-while-inactive).

### Authentication Stack

- **Django REST Framework** for API structure
- **SimpleJWT** for JWT token generation
- **Custom authentication** with Clean Architecture
- **Email notifications** via Celery (async)
- **PostgreSQL** for user storage

---

## Authentication Methods

### 1. Token-Based Authentication

**Best for:** Single Page Applications (SPAs), Mobile Apps

**Flow:**
1. Login → Receive JWT tokens in response body
2. Store tokens in memory (not localStorage for security)
3. Send access token in Authorization header
4. Refresh when access token expires

**Endpoints:**
- Login: `POST /api/v1/auth/token/login/`
- Refresh: `POST /api/v1/auth/token/refresh/`

**Example:**
```bash
# Login
curl -X POST http://localhost:8000/api/v1/auth/token/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "john", "password": "Pass123!"}'

# Response
{
  "access": "eyJhbGci...",  # ACCESS_TOKEN_EXPIRE, default 900s (15 min)
  "refresh": "eyJhbGci...", # REFRESH_TOKEN_EXPIRE, default 604800s (7 days)
  "user": {...}
}

# Use access token
curl -H "Authorization: Bearer eyJhbGci..." \
  http://localhost:8000/api/v1/users/1/
```

**Pros:**
- Works with any client (web, mobile, desktop)
- Stateless (no server-side session)
- Can be used across different domains

**Cons:**
- Client must manage token storage and refresh
- Vulnerable to XSS if stored in localStorage

---

### 2. Cookie-Based Authentication

**Best for:** Traditional Web Applications

**Flow:**
1. Login → Tokens stored in HttpOnly cookies
2. Browser automatically sends cookies with requests
3. Refresh automatically when needed

**Endpoints:**
- Login: `POST /api/v1/auth/cookie/login/`
- Refresh: `POST /api/v1/auth/cookie/refresh/`

**Example:**
```bash
# Login (saves cookies)
curl -X POST http://localhost:8000/api/v1/auth/cookie/login/ \
  -H "Content-Type: application/json" \
  -d '{"identifier": "john", "password": "Pass123!"}' \
  -c cookies.txt

# Use cookies automatically
curl -b cookies.txt \
  http://localhost:8000/api/v1/users/1/
```

**Cookie Settings:**
```python
# Production settings
COOKIE_HTTPONLY = True  # Prevents XSS access
COOKIE_SECURE = True  # HTTPS only
COOKIE_SAMESITE = "Strict"  # CSRF protection
```

**Pros:**
- Automatic token management
- HttpOnly cookies prevent XSS
- Simple client-side implementation

**Cons:**
- Only works in browser
- Requires CORS configuration
- Must handle CSRF for state-changing operations

---

## Both transports are always active

`config/settings.py` registers **both** authenticators unconditionally —
`AUTH` no longer selects one (it is still validated at startup so a typo
fails loudly, but nothing branches on it):

```python
DEFAULT_AUTH_CLASSES = [
    "user.adapter.authentication.jwt_authentication.CustomJWTAuthentication",  # header
    "user.adapter.authentication.jwt_authentication.CookieJWTAuthentication",  # cookie
]
```

DRF tries each in order until one succeeds, so a single running instance
accepts either transport. Nothing is newly trusted — a request still needs a
valid JWT one way or the other.

**Order is deliberate: header first.** `CookieJWTAuthentication` raises
`AuthenticationFailed` on a malformed cookie rather than returning `None`, and
DRF's `Request._authenticate` re-raises any `APIException` instead of trying
the next authenticator. With the cookie class first, a stale or foreign
`access_token` cookie (SECRET_KEY rotation, a cookie from another environment
on a shared host, tampering) would abort the chain and 401 the request even
when it carried a perfectly valid `Authorization` header. Header-first avoids
that; a request with no header still falls through to the cookie
authenticator unchanged. Regression tests:
`user/tests/test_auth_apis.py::TestAuthenticatorOrdering`.

---

## Authentication Flow

### User Registration Flow

Registration creates an **inactive** account and emails an activation link;
login is refused with `403` until that link is opened. The full flow, what the
email actually contains, and the admin-created-user caveat are documented in
**[USER_LIFECYCLE.md](USER_LIFECYCLE.md#1-registration)**.

### Login Flow (Token-Based)

```
┌─────────┐
│ Client  │
└────┬────┘
     │ 1. POST /auth/token/login/
     │    {username, password}
     ↓
┌─────────────────┐
│ AuthViewSet     │ (Adapter Layer)
└────┬────────────┘
     │ 2. Create LoginCredentials
     │    Validate input
     ↓
┌─────────────────┐
│ AuthUserUseCase │ (Domain Layer)
└────┬────────────┘
     │ 3. Verify credentials
     │    - User exists?
     │    - Password correct?
     │    - Account active?
     ↓
┌─────────────────┐
│ AuthRepo        │ (Infrastructure)
└────┬────────────┘
     │ 4. Fetch user from DB
     │    Verify password hash
     ↓
┌─────────────────┐
│ TokenService    │
└────┬────────────┘
     │ 5. Generate JWT tokens
     │    - Access token (ACCESS_TOKEN_EXPIRE, default 15 min)
     │    - Refresh token (REFRESH_TOKEN_EXPIRE, default 7 days)
     ↓
┌─────────┐
│ Client  │ Receives tokens
└─────────┘
```

### Token Refresh Flow

```
┌─────────┐
│ Client  │ Access token expired
└────┬────┘
     │ 1. POST /auth/token/refresh/
     │    {refresh: "token..."}
     ↓
┌─────────────────┐
│ TokenService    │
└────┬────────────┘
     │ 2. Validate refresh token
     │    - Valid signature?
     │    - Not expired?
     │    - Not blacklisted?
     ↓
┌─────────────────┐
│ TokenService    │
└────┬────────────┘
     │ 3. Generate new access token
     ↓
┌─────────┐
│ Client  │ Receives new access token
└─────────┘
```

---

## Password Management

Change, forgot, and reset are account-lifecycle operations rather than
request authentication, so they are documented in full — including the
anti-enumeration behaviour, single-use tokens, expiry, and a known
plain-text-email defect — in
**[USER_LIFECYCLE.md](USER_LIFECYCLE.md#5-password-change-authenticated)**.

Quick reference:

| Operation | Endpoint | Auth | Notes |
|---|---|---|---|
| Change password | `POST /api/v1/auth/change-password/` | Required | Needs the current password |
| Forgot password | `POST /api/v1/auth/forgot-password/` | None | Always `200`, even for unknown addresses |
| Reset password | `POST /api/v1/auth/reset-password/<uidb64>/<token>/` | None | Token is single-use, expires per `PASSWORD_RESET_EXPIRY_MINUTES` |

## Security Features

### 1. User Enumeration Protection

**Problem:** Attackers can discover valid usernames/emails by analyzing error messages.

**Solution:** Generic error messages for login failures.

```python
# ❌ Bad: Reveals if username exists
if not user_exists:
    raise Exception("Username not found")
if not password_valid:
    raise Exception("Password incorrect")

# ✅ Good: Generic error
raise InvalidCredentialsException("Invalid email or password")
```

**Implementation:**
- Login errors: "Invalid email or password" (doesn't reveal which is wrong)
- Forgot password: Always returns success (doesn't reveal if email exists)
- Registration: Only reveals if username/email is taken during creation

---

### 2. Password Strength Requirements

**Requirements:**
- Minimum 8 characters
- At least one uppercase letter (A-Z)
- At least one lowercase letter (a-z)
- At least one digit (0-9)
- At least one special character (!@#$%^&*()_+-=[]{}|;:,.<>?)

**Implementation:**
```python
def validate_password_strength(password: str) -> bool:
    if len(password) < 8:
        return False
    if not re.search(r"[A-Z]", password):
        return False
    if not re.search(r"[a-z]", password):
        return False
    if not re.search(r"\d", password):
        return False
    if not re.search(r"[!@#$%^&*()_+\-=\[\]{}|;:,.<>?]", password):
        return False
    return True
```

**Examples:**
- ✅ Valid: `SecurePass123!`, `MyP@ssw0rd`, `Test1234!`
- ❌ Invalid: `password` (no uppercase, digits, special chars)
- ❌ Invalid: `Pass123` (too short)
- ❌ Invalid: `PASSWORD123!` (no lowercase)

---

### 3. Password Hashing

**Algorithm:** PBKDF2 with SHA256 (Django default)

**Features:**
- Salted hashing (prevents rainbow table attacks)
- Iteration count: 390,000 (slow brute force)
- Automatic rehashing on login (updates old hashes)

**Configuration:**
```python
# config/settings.py
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.Argon2PasswordHasher",
]
```

---

### 4. Token Security

**Access Token:**
- **Lifetime:** 5 minutes (short-lived)
- **Purpose:** API authentication
- **Storage:** Memory (not localStorage)
- **Algorithm:** HS256 (HMAC with SHA-256)

**Refresh Token:**
- **Lifetime:** 24 hours
- **Purpose:** Obtain new access tokens
- **Storage:** HttpOnly cookie (if using cookie mode)
- **Algorithm:** HS256

**Cookie Security (Cookie Mode):**
```python
COOKIE_HTTPONLY = True  # JavaScript cannot access
COOKIE_SECURE = True  # HTTPS only in production
COOKIE_SAMESITE = "Strict"  # Prevent CSRF
```

---

### 5. Email Verification

**Purpose:** Verify user owns the email address

**Flow:**
1. User registers → Account created but inactive
2. Activation email sent with unique token
3. User clicks link → Account activated
4. User can now login

**Security:**
- Token is unique and cryptographically secure
- Token expires (recommended: 24 hours)
- Single-use token (invalidated after activation)

---

### 6. Soft Delete

**Purpose:** Reversible user deletion (GDPR compliance)

**Features:**
- User marked as deleted (not removed from DB)
- Deleted users cannot login
- Admin can restore deleted users
- Hard delete available for permanent removal

**Implementation:**
```python
# Soft delete
user.is_deleted = True
user.is_active = False
user.save()

# Restore
user.is_deleted = False
user.is_active = True
user.save()

# Hard delete (permanent)
user.delete()  # Actually removes from DB
```

---

## Token Management

### JWT Structure

```
eyJhbGci.eyJzdWIi.SflKxwRJ  # header.payload.signature
```

**Header:**
```json
{
  "alg": "HS256",
  "typ": "JWT"
}
```

**Payload (Access Token):**
```json
{
  "token_type": "access",
  "exp": 1709730000,      # Expiration timestamp
  "iat": 1709729700,      # Issued at timestamp
  "jti": "abc123",        # Unique token ID
  "user_id": 1,           # User identifier
  "username": "johndoe"
}
```

**Payload (Refresh Token):**
```json
{
  "token_type": "refresh",
  "exp": 1709816400,      # Expires in 24 hours
  "iat": 1709729700,
  "jti": "xyz789",
  "user_id": 1
}
```

### Token Validation

**Access Token Validation:**
1. Verify signature (uses SECRET_KEY)
2. Check expiration (`exp` claim)
3. Verify token type is "access"
4. Extract user_id from payload

**Refresh Token Validation:**
1. Verify signature
2. Check expiration
3. Verify token type is "refresh"
4. Check if token is blacklisted (optional)

### Token Blacklisting (Optional)

For logout functionality or security incidents:

```python
# Add token to blacklist
BlacklistedToken.objects.create(token=refresh_token, blacklisted_at=timezone.now())

# Check if token is blacklisted
if BlacklistedToken.objects.filter(token=refresh_token).exists():
    raise InvalidTokenException()
```

---

## Email Verification

Covered in **[USER_LIFECYCLE.md](USER_LIFECYCLE.md#3-activation)** —
token verification, why activation links are single-use for free, the
`403`-not-`401` login response while inactive, and the admin/CLI escape
hatches for environments that don't deliver email.

## Security Best Practices

### For Production

1. **Use HTTPS**
   ```python
   SECURE_SSL_REDIRECT = True
   SESSION_COOKIE_SECURE = True
   CSRF_COOKIE_SECURE = True
   ```

2. **Set Strong SECRET_KEY**
   ```bash
   python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
   ```

3. **Configure CORS Properly**
   ```python
   CORS_ALLOWED_ORIGINS = [
       "https://yourdomain.com",
       "https://www.yourdomain.com",
   ]
   CORS_ALLOW_CREDENTIALS = True
   ```

4. **Enable Rate Limiting**
   ```python
   # Limit login attempts
   REST_FRAMEWORK = {
       "DEFAULT_THROTTLE_CLASSES": [
           "rest_framework.throttling.AnonRateThrottle",
       ],
       "DEFAULT_THROTTLE_RATES": {
           "anon": "10/minute",  # 10 login attempts per minute
       },
   }
   ```

5. **Monitor Authentication**
   - Log failed login attempts
   - Alert on suspicious patterns
   - Track token usage

6. **Regular Security Updates**
   ```bash
   pip list --outdated
   pip install --upgrade django djangorestframework djangorestframework-simplejwt
   ```

### For Development

1. **Debug Mode Features**
   - Password reset links printed to console
   - Emails not sent (or sent to console)
   - HTTPS not required

2. **Test Accounts**
   - Create test users with known passwords
   - Don't use in production

---

## Common Issues

### Issue: Token Expired

**Error:**
```json
{
  "detail": "Token is invalid or expired",
  "code": "token_not_valid"
}
```

**Solution:**
Use refresh token to get new access token.

---

### Issue: Authentication Credentials Not Provided

**Error:**
```json
{
  "detail": "Authentication credentials were not provided."
}
```

**Solution:**
Add Authorization header:
```bash
Authorization: Bearer <access_token>
```

---

### Issue: Password Reset Link Not Received

**Cause:** In development mode (`DEBUG=True`), emails are not sent.

**Solution:**
Check Docker logs for reset link:
```bash
docker-compose logs -f web

# Look for:
# ================================================================================
# 🔑 PASSWORD RESET LINK (Development Mode)
# ================================================================================
# Reset Link: http://localhost:3000/reset-password/MQ/abc123-xyz/
```

---

## API Summary

### Authentication Endpoints

| Endpoint | Method | Purpose | Auth Required |
|----------|--------|---------|---------------|
| `/auth/register/` | POST | Register new user | No |
| `/auth/token/login/` | POST | Login (token mode) | No |
| `/auth/cookie/login/` | POST | Login (cookie mode) | No |
| `/auth/token/refresh/` | POST | Refresh access token | No |
| `/auth/cookie/refresh/` | POST | Refresh cookie token | No |
| `/auth/forgot-password/` | POST | Request password reset | No |
| `/auth/reset-password/{uid}/{token}/` | POST | Reset password | No |
| `/auth/change-password/` | POST | Change password | Yes |
| `/auth/logout/` | POST | Logout | Yes |
| `/auth/email-verification/{uid}/{token}/` | GET | Verify email | No |

---

## Further Reading

- [JWT Introduction](https://jwt.io/introduction)
- [OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html)
- [Django Authentication](https://docs.djangoproject.com/en/stable/topics/auth/)
- [DRF SimpleJWT](https://django-rest-framework-simplejwt.readthedocs.io/)
