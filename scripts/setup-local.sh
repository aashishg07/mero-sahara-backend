#!/bin/bash

################################################################################
# Django Backend Boilerplate - Automated Local Setup Script
################################################################################
# This script automates the complete setup process for local development:
# - Checks prerequisites (Docker, Docker Compose)
# - Copies template files (.env, docker-compose.yml, entrypoint.sh)
# - Starts Docker containers (skipped when the stack is already running)
# - Runs database migrations
# - Creates default superuser
################################################################################

set -e  # Exit on any error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Default superuser credentials
SUPERUSER_USERNAME="naxa-dev"
SUPERUSER_PASSWORD="Naxa_admin@dev123"
SUPERUSER_EMAIL="naxa@dev.com"

################################################################################
# Helper Functions
################################################################################

print_header() {
    echo -e "${BLUE}"
    echo "================================================================================"
    echo "$1"
    echo "================================================================================"
    echo -e "${NC}"
}

print_success() {
    echo -e "${GREEN}✓ $1${NC}"
}

print_error() {
    echo -e "${RED}✗ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠ $1${NC}"
}

print_info() {
    echo -e "${BLUE}ℹ $1${NC}"
}

################################################################################
# Prerequisite Checks
################################################################################

check_prerequisites() {
    print_header "Checking Prerequisites"

    # Check if Docker is installed
    if ! command -v docker &> /dev/null; then
        print_error "Docker is not installed!"
        echo "Please install Docker from: https://docs.docker.com/get-docker/"
        exit 1
    fi
    print_success "Docker is installed"

    # Check if Docker Compose is installed
    if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
        print_error "Docker Compose is not installed!"
        echo "Please install Docker Compose from: https://docs.docker.com/compose/install/"
        exit 1
    fi
    print_success "Docker Compose is installed"

    # Check if Docker daemon is running
    if ! docker info &> /dev/null; then
        print_error "Docker daemon is not running!"
        echo "Please start Docker and try again."
        exit 1
    fi
    print_success "Docker daemon is running"

    echo ""
}

################################################################################
# Template Files Setup
################################################################################

setup_template_files() {
    print_header "Setting Up Configuration Files"

    # Check if files already exist
    if [ -f ".env" ] || [ -f "docker-compose.yml" ] || [ -f "entrypoint.sh" ]; then
        echo ""
        print_warning "Configuration files already exist:"
        [ -f ".env" ] && echo "  - .env"
        [ -f "docker-compose.yml" ] && echo "  - docker-compose.yml"
        [ -f "entrypoint.sh" ] && echo "  - entrypoint.sh"
        echo ""
        read -p "Do you want to overwrite them? (y/N): " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            print_info "Skipping file copy, using existing files"
            echo ""
            return 0
        fi
        echo ""
    fi

    # Copy template files
    print_info "Copying template files..."

    DEPLOY="deploy"

    if [ -f "$DEPLOY/env/.env.dev.sample" ]; then
        cp "$DEPLOY/env/.env.dev.sample" .env
        print_success "Created .env"
    else
        print_warning "deploy/env/.env.dev.sample not found, create .env manually"
    fi

    if [ -f "$DEPLOY/docker/docker-compose.local.yml" ]; then
        cp "$DEPLOY/docker/docker-compose.local.yml" docker-compose.yml
        print_success "Created docker-compose.yml"
    fi

    if [ -f "$DEPLOY/docker/entrypoint.dev.sh" ]; then
        cp "$DEPLOY/docker/entrypoint.dev.sh" entrypoint.sh
        chmod +x entrypoint.sh
        print_success "Created entrypoint.sh (made executable)"
    fi

    if [ -f "$DEPLOY/docker/Dockerfile" ]; then
        cp "$DEPLOY/docker/Dockerfile" Dockerfile
        print_success "Created Dockerfile"
    fi

    echo ""
}

################################################################################
# Docker Setup
################################################################################

stack_is_running() {
    [ -n "$(docker-compose ps -q --status running 2>/dev/null)" ]
}

start_docker_containers() {
    print_header "Starting Docker Containers"

    # Re-running this script (to recreate the superuser, re-apply migrations,
    # …) should not force an image rebuild and bounce every service. Only
    # build/start when nothing is up yet.
    if stack_is_running; then
        print_info "Stack is already running — skipping build/start"
        print_success "Using running containers"
        echo ""
        return 0
    fi

    print_info "Building and starting containers..."
    docker-compose up -d --build

    print_success "Docker containers started"
    echo ""
}

wait_for_database() {
    print_header "Waiting for Database"

    print_info "Waiting for PostgreSQL to be ready..."

    # Wait for database to be ready (max 30 seconds)
    COUNTER=0
    MAX_TRIES=30

    while [ $COUNTER -lt $MAX_TRIES ]; do
        if docker-compose exec -T db pg_isready -U postgres &> /dev/null; then
            print_success "Database is ready"
            echo ""
            return 0
        fi

        COUNTER=$((COUNTER + 1))
        echo -n "."
        sleep 1
    done

    echo ""
    print_error "Database failed to start within 30 seconds"
    print_info "Check logs with: docker-compose logs db"
    exit 1
}

################################################################################
# Database Setup
################################################################################

# NOTE: there is deliberately no "create extensions" step here.
# pg_trgm is created by user/migrations/0003_userprofile_userprofile_username_trgm_and_more.py,
# which runs TrigramExtension() against POSTGRES_DB as part of `manage.py migrate`
# below — correctly ordered and idempotent. A manual `psql -d postgres
# CREATE EXTENSION` step used to live here; it targeted the *maintenance*
# database, never the app database, so it was always a no-op. Don't re-add it.

run_migrations() {
    print_header "Running Database Migrations"

    print_info "Applying migrations..."
    docker-compose exec -T web python manage.py migrate

    print_success "Database migrations completed"
    echo ""
}

################################################################################
# Superuser Creation
################################################################################

create_superuser() {
    print_header "Creating Superuser"

    print_info "Creating superuser: $SUPERUSER_USERNAME"

    # Create superuser using Django shell
    docker-compose exec -T web python manage.py shell << EOF
from django.contrib.auth.models import User
from user.models import UserProfile

# Check if user already exists
if User.objects.filter(username='$SUPERUSER_USERNAME').exists():
    print('User already exists!')
else:
    # Create User
    user = User.objects.create_superuser(
        username='$SUPERUSER_USERNAME',
        email='$SUPERUSER_EMAIL',
        password='$SUPERUSER_PASSWORD'
    )

    # Create UserProfile
    UserProfile.objects.create(
        user=user,
        username='$SUPERUSER_USERNAME',
        email='$SUPERUSER_EMAIL',
        first_name='Naxa',
        last_name='Dev'
    )

    print('Superuser created successfully!')
EOF

    print_success "Superuser created"
    print_info "Username: $SUPERUSER_USERNAME"
    print_info "Password: $SUPERUSER_PASSWORD"
    print_info "Email: $SUPERUSER_EMAIL"
    echo ""
}

################################################################################
# Display Information
################################################################################

display_access_info() {
    print_header "Setup Complete! 🎉"

    echo -e "${GREEN}"
    echo "Your Django backend is now running!"
    echo ""
    echo "Access the application at:"
    echo "  📡 API:             http://localhost:8000"
    echo "  📚 Swagger Docs:    http://localhost:8000/api/docs/"
    echo "  🔐 Admin Panel:     http://localhost:8000/admin/"
    echo "  📊 Silk Profiler:   http://localhost:8000/silk/"
    echo ""
    echo "Superuser Credentials:"
    echo "  Username: $SUPERUSER_USERNAME"
    echo "  Password: $SUPERUSER_PASSWORD"
    echo "  Email:    $SUPERUSER_EMAIL"
    echo ""
    echo -e "${NC}"

    echo -e "${BLUE}"
    echo "Useful Commands:"
    echo "  View logs:          docker-compose logs -f"
    echo "  Stop containers:    docker-compose stop"
    echo "  Restart:            docker-compose restart"
    echo "  Shell access:       docker-compose exec web python manage.py shell"
    echo "  Run migrations:     docker-compose exec web python manage.py migrate"
    echo "  Create migration:   docker-compose exec web python manage.py makemigrations"
    echo ""
    echo "Next Steps:"
    echo "  1. Review the documentation in docs/ folder"
    echo "  2. Check out docs/ARCHITECTURE.md to understand the structure"
    echo "  3. Read docs/PERMISSIONS.md to learn about the RBAC system"
    echo "  4. Explore the API at http://localhost:8000/api/docs/"
    echo -e "${NC}"
}

################################################################################
# Error Handler
################################################################################

handle_error() {
    print_error "Setup failed! Check the error messages above."
    print_info "You can view detailed logs with: docker-compose logs"
    exit 1
}

# Set error trap
trap handle_error ERR

################################################################################
# Main Execution
################################################################################

main() {
    clear

    print_header "Django Backend Boilerplate - Local Setup Script"
    echo ""

    check_prerequisites
    setup_template_files
    start_docker_containers
    wait_for_database
    run_migrations
    create_superuser
    display_access_info

    print_success "Setup completed successfully!"
}

# Run main function
main
