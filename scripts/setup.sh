#!/bin/bash
# ========================================
# Server Setup — dev / production
# ========================================
# Copies the deploy templates for a remote dev/staging or production server.
# Both profiles run uWSGI behind nginx; they differ only in which templates
# are copied. For a laptop, use setup-local.sh instead — that one is fully
# automated (starts Docker, migrates, creates a superuser) rather than
# printing next steps.
#
# Usage:
#   ./scripts/setup.sh dev
#   ./scripts/setup.sh production
#   ./scripts/setup.sh            # reads PROJECT_ENVIRONMENT from .env, else asks

set -e

################################################################################
# Environment selection
################################################################################
# Order: CLI argument > PROJECT_ENVIRONMENT in an existing .env > prompt.
# The .env branch is what makes a re-run on an already-configured server
# non-interactive.

normalize_env() {
    # `${1,,}` would be shorter but needs bash 4; macOS still ships 3.2.
    local lowered
    lowered=$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')
    case "$lowered" in
        dev|development) echo "dev" ;;
        prod|production) echo "production" ;;
        *)               echo "" ;;
    esac
}

read_env_from_dotenv() {
    [ -f ".env" ] || return 0
    local value
    # `|| true`: no match is a normal outcome here, not a failure to abort on.
    value=$(grep -E '^[[:space:]]*PROJECT_ENVIRONMENT[[:space:]]*=' .env | tail -n1 | cut -d= -f2- || true)
    # strip whitespace and surrounding quotes
    value=$(echo "$value" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/")
    normalize_env "$value"
}

prompt_for_env() {
    local reply
    echo "" >&2
    echo "Which environment is this server?" >&2
    echo "  1) dev / staging" >&2
    echo "  2) production" >&2
    echo "" >&2
    while true; do
        read -p "Select [1/2]: " -r reply
        case "$reply" in
            1) echo "dev";        return 0 ;;
            2) echo "production"; return 0 ;;
            *) echo "Please enter 1 or 2." >&2 ;;
        esac
    done
}

ENVIRONMENT=""
SOURCE=""

if [ -n "${1:-}" ]; then
    ENVIRONMENT=$(normalize_env "$1")
    if [ -z "$ENVIRONMENT" ]; then
        echo "❌ Unknown environment: '$1'"
        echo "   Expected one of: dev, development, prod, production"
        exit 1
    fi
    SOURCE="argument"
else
    ENVIRONMENT=$(read_env_from_dotenv)
    if [ -n "$ENVIRONMENT" ]; then
        SOURCE="PROJECT_ENVIRONMENT in .env"
    else
        ENVIRONMENT=$(prompt_for_env)
        SOURCE="prompt"
    fi
fi

################################################################################
# Per-environment template set
################################################################################

DEPLOY="deploy"

if [ "$ENVIRONMENT" = "production" ]; then
    BANNER="🚀 Setting up Production Deployment"
    ENV_SAMPLE="$DEPLOY/env/.env.prod.sample"
    COMPOSE_SRC="$DEPLOY/docker/docker-compose.prod.yml"
    ENTRYPOINT_SRC="$DEPLOY/docker/entrypoint.prod.sh"
    UWSGI_SRC="$DEPLOY/uwsgi/uwsgi.prod.ini"
    UWSGI_DEST="uwsgi/uwsgi.prod.ini"
    SECRET_HINT="MINIO_ROOT_PASSWORD (strong password)
  - Email settings (SMTP credentials)"
else
    BANNER="🖥️  Setting up Dev Server"
    ENV_SAMPLE="$DEPLOY/env/.env.dev.sample"
    COMPOSE_SRC="$DEPLOY/docker/docker-compose.dev.yml"
    ENTRYPOINT_SRC="$DEPLOY/docker/entrypoint.dev.sh"
    UWSGI_SRC="$DEPLOY/uwsgi/uwsgi.dev.ini"
    UWSGI_DEST="uwsgi/uwsgi.dev.ini"
    SECRET_HINT="MINIO_ACCESS_KEY / MINIO_SECRET_KEY"
fi

echo "=========================================="
echo "$BANNER"
echo "=========================================="
echo "Environment: $ENVIRONMENT (from $SOURCE)"

################################################################################
# Copy templates
################################################################################

if [ -f ".env" ] || [ -f "docker-compose.yml" ] || [ -f "entrypoint.sh" ]; then
    echo ""
    echo "⚠️  Warning: Configuration files already exist:"
    [ -f ".env" ] && echo "  - .env"
    [ -f "docker-compose.yml" ] && echo "  - docker-compose.yml"
    [ -f "entrypoint.sh" ] && echo "  - entrypoint.sh"
    echo ""
    read -p "Do you want to overwrite them? (y/N): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        echo "❌ Setup cancelled"
        exit 1
    fi
    echo ""
fi

echo "📋 Copying template files..."

cp "$ENV_SAMPLE" .env
echo "  ✅ .env"

cp "$COMPOSE_SRC" docker-compose.yml
echo "  ✅ docker-compose.yml"

cp "$ENTRYPOINT_SRC" entrypoint.sh
chmod +x entrypoint.sh
echo "  ✅ entrypoint.sh (made executable)"

cp "$DEPLOY/docker/Dockerfile" Dockerfile
echo "  ✅ Dockerfile"

mkdir -p uwsgi
cp "$UWSGI_SRC" "$UWSGI_DEST"
echo "  ✅ $UWSGI_DEST"

################################################################################
# Secrets
################################################################################

echo ""
echo "=========================================="
echo "⚠️  Update $ENVIRONMENT Environment Values"
echo "=========================================="
echo ""
echo "Before starting services, edit .env and update:"
echo ""
echo "  - SECRET_KEY"
echo "  - ALLOWED_HOSTS (server IP or domain)"
echo "  - POSTGRES_PASSWORD"
echo "  - $SECRET_HINT"
echo "  - All 'CHANGE-THIS' values"
echo ""
echo "  Note: renaming MINIO_BUCKET_NAME also requires updating the bucket"
echo "  location block in the host nginx config — see deploy/README.md."
echo ""
read -p "Press Enter to open .env in your default editor..."
${EDITOR:-nano} .env

################################################################################
# Next steps
################################################################################

echo ""
echo "=========================================="
echo "✅ $ENVIRONMENT setup complete!"
echo "=========================================="
echo ""
echo "📝 Next steps:"
echo ""
echo "1. Start the services:"
echo "   docker compose up -d --build"
echo ""
echo "2. Create a superuser:"
echo "   docker compose exec web python manage.py createsuperuser"
echo ""
if [ "$ENVIRONMENT" = "production" ]; then
    echo "3. Configure your web server/domain"
    echo ""
fi
echo "Migrations and collectstatic run from entrypoint.sh on container start —"
echo "no manual step needed."
echo ""
echo "=========================================="
