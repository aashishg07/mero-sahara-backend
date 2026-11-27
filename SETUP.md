# Setup Guide

Complete guide for setting up and deploying the Django Backend Boilerplate for local development and production.

---

## Table of Contents

- [Prerequisites](#prerequisites)
- [Quick Setup (Automated)](#quick-setup-automated)
- [Docker Setup](#docker-setup)
- [Local Development Setup](#local-development-setup)
- [Environment Configuration](#environment-configuration)
- [Database Configuration](#database-configuration)
- [Common Tasks](#common-tasks)
- [Scripts](#scripts)
- [Troubleshooting](#troubleshooting)
- [Production Deployment](#production-deployment)

---

## Prerequisites

### For Automated Setup (Recommended)
- **Docker** 20.10+
- **Docker Compose** 1.29+
- **Bash** shell (Linux/macOS/WSL)

### For Local Development (Without Docker)
- **Python** 3.12+
- **PostgreSQL** 17+
- **Redis** 7+ (optional, for caching)
- **Git**

---

## Quick Setup (Automated)

The fastest way to get started! Our automated setup script handles everything.

### What the Script Does

The `scripts/setup-local.sh` script automatically:
- ✅ Checks for Docker and Docker Compose prerequisites
- ✅ Copies template files from `deploy/docker/` and `deploy/env/`:
  - `.env` (from `deploy/env/.env.dev.sample`)
  - `docker-compose.yml` (from `deploy/docker/docker-compose.local.yml`)
  - `entrypoint.sh` (from `deploy/docker/entrypoint.dev.sh`)
  - `Dockerfile` (from `deploy/docker/Dockerfile`)
- ✅ Starts all Docker containers (web, database, redis)
- ✅ Waits for database to be ready
- ✅ Creates PostgreSQL extensions (`pg_trgm` for trigram search)
- ✅ Runs database migrations
- ✅ Creates default superuser:
  - **Username**: `naxa-dev`
  - **Password**: `Naxa_admin@dev123`
  - **Email**: `naxa@dev.com`
- ✅ Displays access URLs and credentials

### Run the Setup Script

```bash
# 1. Clone the repository
git clone <repository-url>
cd backend-boilerplate

# 2. Run the setup script
chmod +x scripts/setup-local.sh
./scripts/setup-local.sh
```

### After Setup

Seed the boilerplate permissions (run once after first setup):
```bash
docker compose exec web python manage.py seed_permissions
```

Access the application:
- **API**: http://localhost:8000
- **Swagger Docs**: http://localhost:8000/api/docs/
- **Admin Panel**: http://localhost:8000/admin/ (login with naxa-dev/Naxa_admin@dev123)
- **Silk Profiler**: http://localhost:8000/silk/

That's it! Your backend is ready. 🎉

---

## Docker Setup

For manual Docker setup without using the automated script.

### 1. Clone Repository

```bash
git clone <repository-url>
cd backend-boilerplate
```

### 2. Copy Configuration Files

```bash
# Copy environment file
cp deploy/env/.env.dev.sample .env

# Copy Docker configuration files
cp deploy/docker/docker-compose.local.yml docker-compose.yml
cp deploy/docker/entrypoint.dev.sh entrypoint.sh && chmod +x entrypoint.sh
cp deploy/docker/Dockerfile .

# Edit .env with your preferred editor (optional)
nano .env  # or vim .env, code .env, etc.
```

**Key variables to review:**

```bash
# Application
DEBUG=True
SECRET_KEY=your-secret-key-here-change-in-production
ALLOWED_HOSTS=localhost,127.0.0.1

# Database (use these for Docker)
DB_NAME=postgres
DB_USER=postgres
DB_PASSWORD=postgres
DB_HOST=db
DB_PORT=5432

# JWT Configuration
ACCESS_TOKEN_EXPIRE=300
REFRESH_TOKEN_EXPIRE=86400

# Email Configuration (optional for development)
EMAIL_HOST=smtp.gmail.com
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password
EMAIL_PORT=587
EMAIL_USE_TLS=True
DEFAULT_FROM_EMAIL=noreply@yourapp.com

# URLs (adjust for your setup)
RESET_PASSWORD_URL=http://localhost:3000/reset-password
LOGIN_URL=http://localhost:3000/login
```

### 3. Build and Start Services

```bash
# Build images
docker-compose build

# Start all services
docker-compose up -d

# View logs
docker-compose logs -f
```

### 4. Run Migrations

```bash
docker exec -it backend-boilerplate-web-1 python manage.py migrate
```

### 5. Seed Permissions

```bash
# Creates all 32 boilerplate permissions (idempotent — safe to re-run)
docker exec -it backend-boilerplate-web-1 python manage.py seed_permissions
```

### 6. Create Superuser

```bash
docker exec -it backend-boilerplate-web-1 python manage.py createsuperuser
```

### 7. Access the Application

- **API**: http://localhost:8000
- **Swagger Docs**: http://localhost:8000/api/docs/
- **Admin Panel**: http://localhost:8000/admin/

### 7. Stop Services

```bash
# Stop services
docker-compose stop

# Stop and remove containers
docker-compose down

# Stop and remove containers + volumes (removes database data)
docker-compose down -v
```

---

## Local Development Setup

### 1. Clone Repository

```bash
git clone <repository-url>
cd backend-boilerplate
```

### 2. Create Virtual Environment

```bash
# Create virtual environment
python -m venv venv

# Activate virtual environment
# On macOS/Linux:
source venv/bin/activate

# On Windows:
venv\Scripts\activate
```

### 3. Install Dependencies

```bash
pip install --upgrade pip

# Local development (runtime deps + test/lint/profiling tooling):
pip install -r requirements-dev.txt

# Runtime deps only (what the production image installs):
pip install -r deploy/dependencies/requirements.txt
```

### 4. Set Up PostgreSQL

```bash
# Install PostgreSQL (if not already installed)
# On macOS:
brew install postgresql@17
brew services start postgresql@17

# On Ubuntu/Debian:
sudo apt-get install postgresql-17
sudo systemctl start postgresql

# Create database
createdb backend_boilerplate

# Or using psql:
psql postgres
CREATE DATABASE backend_boilerplate;
CREATE USER postgres WITH PASSWORD 'postgres';
GRANT ALL PRIVILEGES ON DATABASE backend_boilerplate TO postgres;
\q
```

### 5. Environment Configuration

```bash
cp deploy/env/.env.dev.sample .env
```

Edit `.env` for local setup:

```bash
DEBUG=True
SECRET_KEY=your-secret-key-here

# Local Database
DB_NAME=backend_boilerplate
DB_USER=postgres
DB_PASSWORD=postgres
DB_HOST=localhost
DB_PORT=5432
```

### 6. Run Migrations

```bash
python manage.py migrate
```

### 7. Seed Permissions

```bash
# Creates all 32 boilerplate permissions (idempotent — safe to re-run)
python manage.py seed_permissions
```

### 8. Create Superuser

```bash
python manage.py createsuperuser
```

### 9. Collect Static Files

```bash
python manage.py collectstatic --noinput
```

### 10. Run Development Server

```bash
python manage.py runserver
```

Access at http://localhost:8000

---

## Database Configuration

### PostgreSQL with Trigram Extension

This project uses PostgreSQL trigram similarity for user search. The extension is automatically created during migrations.

```sql
-- Check if extension is installed
SELECT * FROM pg_extension WHERE extname = 'pg_trgm';

-- Manually install if needed
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```

### Connection Pooling

For production, configure connection pooling in `config/settings.py`:

```python
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "CONN_MAX_AGE": 600,  # 10 minutes
        "OPTIONS": {
            "connect_timeout": 10,
        },
    }
}
```

---

## Environment Variables

**`deploy/env/.env.dev.sample` and `.env.prod.sample` are the canonical
reference** — every variable is documented inline there, including the ones
that only matter for a particular storage or TLS setup. Copy one to `.env`
and work through it. The summary below covers only what you must set to boot.

### Required — startup aborts without these

| Variable | Description | Example |
|----------|-------------|---------|
| `SECRET_KEY` | Signs sessions and all JWTs | `django-insecure-xyz...` |
| `POSTGRES_DB` | Database name | `naxa_db` |
| `POSTGRES_USER` | Database user | `postgres` |
| `POSTGRES_PASSWORD` | Database password | `postgres` |

### Commonly set

| Variable | Description | Default |
|----------|-------------|---------|
| `DEBUG` | Must be the literal `True` to enable; never in production | `False` |
| `ALLOWED_HOSTS` | Comma-separated hostnames Django answers for | `*` |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `db` inside compose, `localhost` on the host | `db` / `5432` |
| `REDIS_URL` | Django cache **and** Celery broker/result backend | `redis://redis:6379/1` |
| `CORS_ALLOWED_ORIGINS` | Origins allowed to make credentialed requests | *(empty)* |
| `CSRF_TRUSTED_ORIGINS` | Origins trusted for CSRF on unsafe methods | *(empty)* |
| `BACKEND_URL` | Public base URL of this service; builds the activation link | `http://localhost:8000` |
| `SEND_EMAILS` | Master switch for outbound mail | `True` |
| `LOG_LEVEL` / `DJANGO_LOG_LEVEL` / `DJANGO_DB_LOG_LEVEL` | Log verbosity; set the last to `DEBUG` to see every SQL query | `INFO` |

### JWT / cookies

| Variable | Description | Default |
|----------|-------------|---------|
| `ACCESS_TOKEN_EXPIRE` | Access token lifetime (seconds); also the cookie max-age | `900` (15 min) |
| `REFRESH_TOKEN_EXPIRE` | Refresh token lifetime (seconds) | `604800` (7 days) |
| `COOKIE_SECURE` | HTTPS-only auth cookies — **True in production** | `True` |
| `COOKIE_SAMESITE` | `Lax` same-site; `None` (+ Secure) for a cross-site frontend | `Lax` |
| `AUTH` | Validated (`jwt`\|`cookie`) but **no longer selects anything** — both authenticators are always registered | `jwt` |

### Email

| Variable | Description | Example |
|----------|-------------|---------|
| `EMAIL_BACKEND` | Use the console backend locally to print emails to stdout | `django.core.mail.backends.smtp.EmailBackend` |
| `EMAIL_HOST` | SMTP server | `smtp.gmail.com` |
| `EMAIL_HOST_USER` | SMTP username | `your-email@gmail.com` |
| `EMAIL_HOST_PASSWORD` | SMTP password | `your-app-password` |
| `DEFAULT_FROM_EMAIL` | From address on outbound mail | `noreply@yourdomain.com` |

Port and TLS are **not** env-configurable — they're derived from
`PROJECT_ENVIRONMENT` (`production` uses implicit SSL on 465, anything else
uses the standard TLS path).

### Object storage (optional)

| Variable | Description |
|----------|-------------|
| `OBJECT_STORAGE` | `S3`, `MINIO`, or unset for local media. Validated at startup |
| `STATIC_STORAGE` | `local` or `s3`; independent of `OBJECT_STORAGE` |
| `AWS_REGION` | AWS region (note: **not** `AWS_S3_REGION_NAME`) |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | AWS credentials |
| `AWS_STORAGE_BUCKET_NAME` | S3 bucket name |
| `MINIO_*` | MinIO equivalents — see the sample files, several affect nginx routing |

---

## Running the Application

### Development Mode

```bash
# With Docker
docker-compose up

# Without Docker
python manage.py runserver
```

### Running Background Tasks

```bash
# Start Celery worker (in separate terminal)
celery -A config worker -l info

# Start Celery beat (scheduled tasks)
celery -A config beat -l info
```

### Running Tests

```bash
# Run all tests
python manage.py test

# Run specific app tests
python manage.py test user

# Run with coverage
coverage run --source='.' manage.py test
coverage report
coverage html  # Generate HTML report
```

---

## Common Tasks

### Database Management

```bash
# Create migrations
python manage.py makemigrations

# Apply migrations
python manage.py migrate

# Check migration status
python manage.py showmigrations

# Rollback migration
python manage.py migrate user 0001

# Reset database (Docker)
docker-compose down -v
docker-compose up -d
docker exec -it backend-boilerplate-web-1 python manage.py migrate
```

### User Management

```bash
# Create superuser
python manage.py createsuperuser

# Change user password
python manage.py changepassword <username>

# Shell access
python manage.py shell
```

### Static Files

```bash
# Collect static files
python manage.py collectstatic

# Find static file location
python manage.py findstatic <filename>
```

### Docker Commands

```bash
# View logs
docker-compose logs -f web

# Execute commands in container
docker exec -it backend-boilerplate-web-1 python manage.py <command>

# Access database
docker exec -it backend-boilerplate-db-1 psql -U postgres

# Rebuild specific service
docker-compose build web
docker-compose up -d web

# View container status
docker-compose ps

# Remove all containers and volumes
docker-compose down -v
```

---

## Scripts

The project includes automated setup scripts to streamline the deployment process.

### Local Setup Script

**Location**: `scripts/setup-local.sh`

This script automates the complete local development setup process.

**What it does:**
1. Checks for Docker and Docker Compose prerequisites
2. Copies template configuration files:
   - `.env` from `deploy/env/.env.dev.sample`
   - `docker-compose.yml` from `deploy/docker/docker-compose.local.yml`
   - `entrypoint.sh` from `deploy/docker/entrypoint.dev.sh`
   - `Dockerfile` from `deploy/docker/Dockerfile`
3. Starts all Docker containers (web, database, redis) — skipped when the stack
   is already running, so a re-run does not force a rebuild
4. Waits for PostgreSQL to be ready
5. Runs database migrations (which also create the `pg_trgm` extension, via
   `user/migrations/0003_..._trgm_...`)
6. Creates default superuser:
   - Username: `naxa-dev`
   - Password: `Naxa_admin@dev123`
   - Email: `naxa@dev.com`

**Usage:**
```bash
chmod +x scripts/setup-local.sh
./scripts/setup-local.sh
```

### Server Setup Script (dev / production)

**Location**: `scripts/setup.sh`

Prepares the project for a remote dev/staging or production server. Both
profiles run uWSGI behind nginx and differ only in which templates are copied,
so they share one script.

**Environment selection**, in order:
1. CLI argument — `dev`/`development` or `prod`/`production`
2. `PROJECT_ENVIRONMENT` in an existing `.env` (so a re-run on a configured
   server needs no argument)
3. Interactive prompt

**What it does:**
1. Copies configuration files for the selected environment:
   - `.env` from `deploy/env/.env.<dev|prod>.sample`
   - `docker-compose.yml` from `deploy/docker/docker-compose.<dev|prod>.yml`
   - `entrypoint.sh` from `deploy/docker/entrypoint.<dev|prod>.sh`
   - `Dockerfile` from `deploy/docker/Dockerfile`
   - `uwsgi/uwsgi.<dev|prod>.ini` from `deploy/uwsgi/`
2. Prompts you to update secrets
3. Opens `.env` in your editor

**Usage:**
```bash
chmod +x scripts/setup.sh
./scripts/setup.sh dev
./scripts/setup.sh production
./scripts/setup.sh              # picks up PROJECT_ENVIRONMENT from .env
```

**Important**: after running it for production, you must:
- Update `SECRET_KEY` with a strong random key
- Configure `ALLOWED_HOSTS` with your domain
- Set strong passwords for database and services
- Configure email SMTP settings
- Update all values marked with `CHANGE-THIS`

---

## Troubleshooting

### Port Already in Use

```bash
# Find process using port 8000
lsof -i :8000

# Kill process
kill -9 <PID>

# Or change port in docker-compose.yml
ports:
  - "8001:8000"
```

### Database Connection Issues

```bash
# Check database is running
docker-compose ps db

# View database logs
docker-compose logs db

# Test connection
docker exec -it backend-boilerplate-db-1 psql -U postgres -d postgres

# Reset database
docker-compose down -v
docker-compose up -d db
```

### Migration Errors

```bash
# Fake migration if already applied manually
python manage.py migrate --fake user 0001

# Reset all migrations (WARNING: data loss)
python manage.py migrate user zero
python manage.py migrate

# Clear migration table (advanced)
docker exec -it backend-boilerplate-db-1 psql -U postgres -d postgres
DELETE FROM django_migrations WHERE app = 'user';
```

### Permission Denied Errors

```bash
# Fix file permissions (Linux/Mac)
sudo chown -R $USER:$USER .

# Docker volume permissions
docker-compose down
docker volume rm backend-boilerplate_postgres_data
docker-compose up -d
```

### Email Not Sending

```bash
# In development, check Docker logs
docker-compose logs -f web

# Reset links are printed to console when DEBUG=True

# Test email configuration
python manage.py shell
from django.core.mail import send_mail
send_mail('Test', 'Test message', 'from@example.com', ['to@example.com'])
```

### Password Reset Links in Development

When `DEBUG=True`, password reset links are printed to the console/Docker logs instead of being emailed:

```bash
# View logs to see reset link
docker-compose logs -f web

# Look for output like:
# ================================================================================
# 🔑 PASSWORD RESET LINK (Development Mode)
# ================================================================================
# User: username (user@example.com)
# Reset Link: http://localhost:3000/reset-password/abc/123-xyz/
# Token expires in: 15 minutes
# ================================================================================
```

### Celery Not Running

```bash
# Check Redis connection
docker-compose ps redis

# Test Redis
docker exec -it backend-boilerplate-redis-1 redis-cli ping

# Restart Celery
docker-compose restart celery
docker-compose logs -f celery
```

### Swagger Authentication

To test authenticated endpoints in Swagger:

1. Login using POST `/api/v1/auth/token/login/` to get tokens
2. Copy the `access` token
3. Click the "Authorize" button in Swagger UI
4. Enter: `Bearer <your-access-token>`
5. Click "Authorize"

---

## Production Deployment

### 1. Security Checklist

- [ ] Set `DEBUG=False`
- [ ] Generate strong `SECRET_KEY`
- [ ] Configure `ALLOWED_HOSTS`
- [ ] Use environment variables for secrets
- [ ] Enable HTTPS (`SECURE_SSL_REDIRECT=True`)
- [ ] Set secure cookie flags
- [ ] Configure CORS properly
- [ ] Enable PostgreSQL SSL
- [ ] Set up firewall rules
- [ ] Configure rate limiting

### 2. Environment Configuration

```bash
# Production .env
DEBUG=False
SECRET_KEY=<strong-random-key>
ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com

# Database with SSL
DB_HOST=your-db-host.rds.amazonaws.com
DB_SSL_REQUIRE=True

# Email
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend

# AWS S3
USE_S3=True
AWS_ACCESS_KEY_ID=<your-key>
AWS_SECRET_ACCESS_KEY=<your-secret>

# Security
COOKIE_SECURE=True
COOKIE_HTTPONLY=True
COOKIE_SAMESITE=Strict
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
```

### 3. Generate Strong SECRET_KEY

```bash
python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
```

### 4. Build Production Image

```bash
# Build production image
docker-compose -f docker-compose.prod.yml build

# Push to registry
docker tag backend-boilerplate:latest your-registry/backend-boilerplate:latest
docker push your-registry/backend-boilerplate:latest
```

### 5. Deploy

```bash
# Deploy with docker-compose
docker-compose -f docker-compose.prod.yml up -d

# Or deploy to cloud provider (AWS ECS, Google Cloud Run, etc.)
```

### 6. Post-Deployment

```bash
# Run migrations
docker exec -it <container> python manage.py migrate

# Collect static files
docker exec -it <container> python manage.py collectstatic --noinput

# Create superuser
docker exec -it <container> python manage.py createsuperuser

# Check deployment
python manage.py check --deploy
```

### 7. Monitoring

- Set up application monitoring (Sentry, New Relic)
- Configure log aggregation (ELK Stack, CloudWatch)
- Set up health checks
- Configure database backups
- Monitor Celery queues

---

## Testing the Setup

### Quick Health Check

```bash
# Check if services are running
docker-compose ps

# Check if web server responds
curl http://localhost:8000/api/docs/

# Check database connection
docker exec -it backend-boilerplate-web-1 python manage.py dbshell
```

### Test Authentication Flow

```bash
# Register a new user
curl -X POST http://localhost:8000/api/v1/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "testuser",
    "email": "test@example.com",
    "password": "Test@1234",
    "first_name": "Test",
    "last_name": "User"
  }'

# Login
curl -X POST http://localhost:8000/api/v1/auth/token/login/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "testuser",
    "password": "Test@1234"
  }'
```

---

## Next Steps

After setup is complete:

1. Read [docs/API_REFERENCE.md](docs/API_REFERENCE.md) for API documentation
2. Review [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for architecture overview
3. Check [docs/AUTHENTICATION.md](docs/AUTHENTICATION.md) for auth flow details
4. Explore Swagger docs at http://localhost:8000/api/docs/
5. Access admin panel at http://localhost:8000/admin/

---

## Getting Help

If you encounter issues:

1. Check this troubleshooting section
2. Review Docker/application logs
3. Consult project documentation
4. Check Django documentation
5. Open an issue on the repository

---

## Useful Resources

- [Django Documentation](https://docs.djangoproject.com/)
- [Django REST Framework](https://www.django-rest-framework.org/)
- [Docker Documentation](https://docs.docker.com/)
- [PostgreSQL Documentation](https://www.postgresql.org/docs/)
- [SimpleJWT Documentation](https://django-rest-framework-simplejwt.readthedocs.io/)
