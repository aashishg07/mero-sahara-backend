#!/bin/bash
# Backend Boilerplate - Development Commands
# Usage: source scripts/dev.sh && dev <command>

dev() {
    case "${1:-help}" in
        # === Server ===
        server)
            python manage.py runserver 0.0.0.0:8000
            ;;
        shell)
            python manage.py shell
            ;;

        # === Database ===
        migrate)
            python manage.py migrate
            ;;
        makemigrations)
            python manage.py makemigrations ${2:-}
            ;;
        dbshell)
            python manage.py dbshell
            ;;

        # === Docker ===
        up)
            docker compose up -d
            ;;
        down)
            docker compose down
            ;;
        logs)
            docker compose logs -f ${2:-web}
            ;;
        build)
            docker compose build
            ;;

        # === Users ===
        superuser)
            python manage.py createsuperuser
            ;;

        # === Geodata ===
        load-geo)
            python manage.py load_province && \
            python manage.py load_district && \
            python manage.py load_municipality && \
            python manage.py load_ward
            ;;

        # === Testing ===
        test)
            pytest ${2:-} -v
            ;;

        # === Tools ===
        silk)
            echo "Silk profiler: http://localhost:8000/silk/"
            ;;
        swagger)
            echo "Swagger UI: http://localhost:8000/api/docs/"
            ;;
        install)
            pip install -r requirements-dev.txt
            ;;

        # === Help ===
        *)
            echo "Backend Boilerplate Dev Commands:"
            echo ""
            echo "  Server:"
            echo "    dev server          - Run dev server (0.0.0.0:8000)"
            echo "    dev shell           - Django shell"
            echo ""
            echo "  Database:"
            echo "    dev migrate         - Run migrations"
            echo "    dev makemigrations  - Create migrations (optional: app name)"
            echo "    dev dbshell         - PostgreSQL shell"
            echo ""
            echo "  Docker:"
            echo "    dev up              - Start containers (web + db)"
            echo "    dev down            - Stop containers"
            echo "    dev logs [service]  - Tail logs (default: web)"
            echo "    dev build           - Rebuild images"
            echo ""
            echo "  Data:"
            echo "    dev superuser       - Create superuser"
            echo "    dev load-geo        - Load Nepal geodata fixtures"
            echo ""
            echo "  Testing:"
            echo "    dev test [path]     - Run pytest"
            echo ""
            echo "  Tools:"
            echo "    dev silk            - Silk profiler URL"
            echo "    dev swagger         - Swagger docs URL"
            echo "    dev install         - Install requirements"
            ;;
    esac
}
