# Mero Sahara — backend

Service-coordination platform that connects families with verified local assistants for their parents
(Kathmandu Valley first). Django 5 + DRF + PostgreSQL/PostGIS + Celery/Redis + S3-compatible storage,
as a **modular monolith** (SRS §3).

- **Frontend contract:** [docs/FRONTEND_INTEGRATION.md](docs/FRONTEND_INTEGRATION.md) (Flutter apps + React admin)
- **Domain code:** `apps/` — one Django app per SRS domain (`accounts, families, parents, invitations,
  assistants, services, service_requests, assignments, tasks, attendance, expenses, compensation,
  invoices, payments, notifications, reviews, support, emergencies, reports, audit`). Each has
  `models.py`, `usecases.py` (business rules + transactions), `serializers.py`, `views.py` (thin), `urls.py`.
- **Template foundation** (auth plumbing, RBAC, storage, exception handling, health checks, Docker) is the
  original boilerplate documented below and in `docs/`.

```bash
docker compose up -d                              # db, redis, minio, web, worker, beat
docker compose exec web python manage.py migrate  # also seeds the six admin roles
docker compose exec web python manage.py seed_catalog          # areas, categories, services, expense categories
docker compose exec web python manage.py create_staff --email you@example.com --name "You" --role "Super Administrator"
docker compose exec web pip install -r requirements-dev.txt && docker compose exec web pytest apps
```

Business rules that are enforced in code **and** (where it matters) by database constraints — see the tests in
`apps/tests/`: one active task per assistant (partial unique index + row locks), server-side work time, break
time excluded, customer invoice and assistant compensation fully independent, compensation payable the moment
hours are approved, payment success only ever set after server-side provider verification (idempotent,
replay-safe), family/parent isolation (other families get 404), immutable audit log.

Open business decisions from SRS §15 are **settings, not code** (`/api/v1/admin/settings/platform/`):
tax, rounding/minimum billable time, who confirms hours, invoice due period. The payment gateway and the SMS/push
providers are pluggable (`apps/payments/providers.py`, `apps/notifications/channels.py`).

---

# 🚀 Django Backend Boilerplate

> Production-ready Django REST API boilerplate with Clean Architecture, advanced RBAC, JWT authentication, and modern development practices.

[![Django](https://img.shields.io/badge/Django-5.2%20LTS-green.svg)](https://www.djangoproject.com/)
[![DRF](https://img.shields.io/badge/DRF-3.18-blue.svg)](https://www.django-rest-framework.org/)
[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostGIS-15--3.3-316192.svg)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED.svg)](https://www.docker.com/)

---

## 🎯 What is This Boilerplate?

A **fully-featured Django backend starter** that saves you weeks of development time. Built with industry best practices, this boilerplate provides a solid foundation for building scalable REST APIs with advanced features out of the box.

### Perfect For:
- 🏢 **SaaS Applications** with multi-tenant needs
- 📊 **Enterprise Projects** requiring role-based access control
- 🚀 **Startups** needing rapid MVP development
- 🎓 **Learning** Clean Architecture and modern Django practices

---

## ✨ Key Features

### 🔐 Advanced Authentication & Authorization
- **JWT Authentication** (Token & Cookie-based)
- **Scoped RBAC** (Role-Based Access Control with multi-tenant support)
  - Global, Organization, Project, and Campaign scopes
  - No automatic fallback (explicit permission checks)
- **Email Verification** with activation links
- **Password Management** (Reset, Change, Forgot Password)
- **User Enumeration Protection**

### 🏗️ Clean Architecture
- **Domain-Driven Design** with clear separation of concerns
- **Hexagonal Architecture** (Ports & Adapters pattern)
- **Repository Pattern** for data access
- **Use Cases** for business logic
- **Framework-independent** domain layer

### 👥 User Management
- User Registration, Login, Profile Management
- **Soft Delete** (reversible) & **Hard Delete** (GDPR-compliant)
- **Advanced Search** with PostgreSQL trigram similarity
- Image upload with automatic EXIF removal

### 🛠️ Developer Experience
- **Docker & Docker Compose** ready
- **Automated Setup Script** (`scripts/setup-local.sh`)
- **Swagger/OpenAPI** documentation
- **Django Silk** + **debug-toolbar** for profiling (DEBUG-only)
- **Ruff** lint + format, **pytest** suite, **pre-commit** hooks
- **Custom Exception Handling**
- **Standardized API Responses**

### 📦 Production Ready
- **PostgreSQL** with connection pooling
- **Redis** for caching
- **Celery** for async tasks
- **AWS S3** support for file storage
- **Database indexing** (B-tree, GIN trigram)
- **Soft delete manager** with custom QuerySets

---

## 🚀 Quick Start

### Option 1: Automated Setup (Recommended)

```bash
# Clone the repository
git clone <repository-url>
cd backend-boilerplate

# Run the automated setup script (copies docker files, .env, and starts everything)
chmod +x scripts/setup-local.sh
./scripts/setup-local.sh
```

The setup script automatically handles:
- ✅ **Checks prerequisites** (Docker, Docker Compose)
- ✅ **Copies template files** (.env, docker-compose.yml, entrypoint.sh from deploy/docker/ and deploy/env/)
- ✅ **Starts Docker containers** (web, database, redis)
- ✅ **Waits for database** to be ready
- ✅ **Creates PostgreSQL extensions** (pg_trgm for trigram search)
- ✅ **Runs database migrations**
- ✅ **Creates default superuser** (username: `naxa-dev`, password: `Naxa_admin@dev123`, email: `naxa@dev.com`)
- ✅ Display access URLs

### Option 2: Manual Setup

```bash
# 1. Copy configuration files
cp deploy/env/.env.dev.sample .env
cp deploy/docker/docker-compose.local.yml docker-compose.yml
cp deploy/docker/entrypoint.dev.sh entrypoint.sh && chmod +x entrypoint.sh
cp deploy/docker/Dockerfile .

# 2. Start Docker containers
docker-compose up -d

# 3. Wait for database and create extensions
docker-compose exec db psql -U postgres -d postgres -c "CREATE EXTENSION IF NOT EXISTS pg_trgm;"

# 4. Run migrations
docker-compose exec web python manage.py migrate

# 5. Create superuser
docker-compose exec web python manage.py createsuperuser
```

### Access the Application

- **API**: http://localhost:8000
- **Swagger Docs**: http://localhost:8000/api/docs/ — `DEBUG=True` only
- **Admin Panel**: http://localhost:8000/admin/
- **Silk Profiler**: http://localhost:8000/silk/ — `DEBUG=True` **and**
  `requirements-dev.txt` installed. The Docker image installs
  `deploy/dependencies/requirements.txt` (runtime only), so this 404s in a
  container unless you add the dev deps.

📖 **Detailed setup instructions**: [SETUP.md](SETUP.md)

---

## 📁 Project Structure

```
backend-boilerplate/
├── config/              # Django settings and main URLs
├── common/              # Shared utilities (exceptions, pagination, managers)
├── user/                # User module (Clean Architecture example)
│   ├── domain/          # Business logic (framework-independent)
│   │   ├── entity/      # Domain entities
│   │   ├── usecase/     # Business use cases
│   │   ├── ports/       # Repository interfaces
│   │   └── error/       # Domain errors
│   ├── adapter/         # External interfaces (HTTP, serializers)
│   │   ├── views/       # DRF viewsets
│   │   ├── serializers/ # Request/Response serializers
│   │   └── urls/        # URL routing
│   ├── db/              # Data access layer
│   │   └── repository/  # Repository implementations
│   ├── models.py        # Django ORM models
│   └── services/        # External service integrations
├── docs/                     # Comprehensive documentation
├── scripts/                  # Setup, backup and dev utility scripts
├── deploy/                   # Deployment templates (docker, env, uwsgi, deps)
│   └── dependencies/
│       └── requirements.txt  # Runtime dependencies (installed by the image)
├── pyproject.toml            # ruff + pytest configuration
└── requirements-dev.txt      # Local dev + CI tooling (tests, lint, profiling)
```

**Architecture**: Clean/Hexagonal Architecture with Domain-Driven Design

📖 **Architecture deep-dive**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## 🔌 API Overview

### Authentication (`/api/v1/auth/`)
- User registration, login, logout
- JWT token management
- Password reset and change
- Email verification

### User Management (`/api/v1/users/`)
- User search and retrieval
- Profile management
- Soft/hard delete operations (admin)

### RBAC (`/api/v1/roles/`, `/api/v1/permissions/`, `/api/v1/user-roles/`)
- Role management (CRUD)
- Permission management (CRUD)
- Scoped role assignments (global, organization, project)
- Permission checking in specific scopes

📖 **Full API documentation**: [docs/API_REFERENCE.md](docs/API_REFERENCE.md)

---

## 📚 Documentation

| Document | Description |
|----------|-------------|
| **[SETUP.md](SETUP.md)** | Complete setup guide for local & production deployment |
| **[docs/NEW_PROJECT_CHECKLIST.md](docs/NEW_PROJECT_CHECKLIST.md)** | Forking this for a real project: required vs. essential env vars, superuser IP allowlist, SiteInfo, permission grants |
| **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** | Clean Architecture overview, patterns, guidelines |
| **[docs/AUTHENTICATION.md](docs/AUTHENTICATION.md)** | Login transports (cookie vs header JWT), tokens, refresh, security |
| **[docs/USER_LIFECYCLE.md](docs/USER_LIFECYCLE.md)** | Registration, email activation, password change/reset, deactivation |
| **[docs/PERMISSIONS.md](docs/PERMISSIONS.md)** | RBAC system, scoped permissions, implementation guide |
| **[docs/COMMON_MODULE.md](docs/COMMON_MODULE.md)** | Shared utilities, pagination, soft delete, managers |
| **[docs/EXCEPTIONS.md](docs/EXCEPTIONS.md)** | Exception handling, custom exceptions, error responses |
| **[docs/API_REFERENCE.md](docs/API_REFERENCE.md)** | Complete API endpoint reference with examples |
| **[docs/USER_PERMISSION_ROLE_WORKFLOWS.md](docs/USER_PERMISSION_ROLE_WORKFLOWS.md)** | Request/response workflows for user, role, permission APIs |
| **[docs/CHART_IMPLEMENTATION.md](docs/CHART_IMPLEMENTATION.md)** | Chart data endpoint patterns and utilities |
| **[docs/GEOJSON_IMPLEMENTATION.md](docs/GEOJSON_IMPLEMENTATION.md)** | Dynamic GeoJSON endpoint implementation guide |
| **[docs/VECTOR_TILE_IMPLEMENTATION.md](docs/VECTOR_TILE_IMPLEMENTATION.md)** | Mapbox Vector Tile (MVT) endpoint implementation guide |
| **[docs/SEARCH_AND_INDEXES.md](docs/SEARCH_AND_INDEXES.md)** | Trigram search: required extension migration, choosing the similarity function, thresholds |

---



## 🔧 Configuration

Key environment variables (full list in `deploy/env/.env.dev.sample` / `.env.prod.sample`):

```bash
# Application — SECRET_KEY and the POSTGRES_* trio are required; the app
# refuses to start without them.
DEBUG=True
SECRET_KEY=your-secret-key

# Database
POSTGRES_DB=naxa_db
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_HOST=db
POSTGRES_PORT=5432

# Cache + Celery broker (one URL drives all three)
REDIS_URL=redis://redis:6379/1

# JWT — ACCESS_TOKEN_EXPIRE doubles as the auth cookie's max-age
ACCESS_TOKEN_EXPIRE=900
REFRESH_TOKEN_EXPIRE=604800

# Email (console backend prints to stdout in development)
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_HOST_USER=your-email@gmail.com

# Public base URL of this service — builds the account-activation link
BACKEND_URL=http://localhost:8000

# Storage (optional): S3 | MINIO | unset for local media
OBJECT_STORAGE=
```

📖 **All configuration options**: [SETUP.md#environment-variables](SETUP.md#environment-variables)

---

## 🧪 Testing

```bash
# Run all tests
docker-compose exec web python manage.py test

# Run with coverage
docker-compose exec web coverage run --source='.' manage.py test
docker-compose exec web coverage report
```

---

## 🚢 Deployment

### Quick Production Checklist
- [ ] Set `DEBUG=False`
- [ ] Configure strong `SECRET_KEY`
- [ ] Set `ALLOWED_HOSTS`
- [ ] Enable HTTPS
- [ ] Configure PostgreSQL with SSL
- [ ] Set up Redis for production
- [ ] Configure AWS S3 for media files
- [ ] Set up monitoring and logging

📖 **Complete deployment guide**: [SETUP.md#production-deployment](SETUP.md#production-deployment)



<div align="center">

**Ready to build something amazing?**

Start with `./scripts/setup-local.sh` and check out [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) to understand the patterns.

---

Maintained By NAXA (naxa.com.np)

</div>
