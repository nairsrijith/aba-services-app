#!/usr/bin/env bash
set -e

DB_HOST=${POSTGRES_HOST:-aba_db}
DB_PORT=${POSTGRES_PORT:-5432}

echo "Waiting for Postgres at ${DB_HOST}:${DB_PORT}..."
until pg_isready -h "$DB_HOST" -p "$DB_PORT"; do
  sleep 1
done
echo "Postgres is available."

# ensure FLASK_APP points to factory
export FLASK_APP=${FLASK_APP:-app:create_app}

echo "Checking database schema..."
if python -c '
from app import create_app, db
from sqlalchemy import inspect

app = create_app()
with app.app_context():
    raise SystemExit(0 if not inspect(db.engine).get_table_names() else 1)
'; then
    echo "Fresh database detected. Initializing the current schema..."
    python init_db.py
    flask db stamp head
    echo "Database initialization completed."
else
    echo "Existing database detected. Applying migrations..."
    flask db upgrade
    echo "Database migrations completed successfully."
    echo "Starting database initialization..."
    python init_db.py
    echo "Database initialization completed."
fi

# Set up cron job for invoice reminders based on settings
echo "Setting up cron job for invoice reminders..."
# Use the same python executable the container will use so cron runs the
# environment that has installed packages (avoid system/python path mismatch).
PYTHON_BIN=$(command -v python || command -v python3 || true)
if [ -z "$PYTHON_BIN" ]; then
    PYTHON_BIN=/usr/bin/python
fi
export PYTHON_BIN
python setup_cron_schedule.py

# Create log directory for cron jobs if it doesn't exist
mkdir -p /var/log
chmod 777 /var/log

# Start cron daemon in the background with process supervision
echo "Starting cron daemon..."
# Run cron in foreground mode instead of using service (which creates background process)
# This allows proper signal handling when container is shut down
/usr/sbin/cron -f &
CRON_PID=$!
echo "Cron daemon started with PID $CRON_PID"

# Trap signals to ensure cron is gracefully shut down
trap "kill $CRON_PID 2>/dev/null || true; exit 0" SIGTERM SIGINT

# Give cron a moment to initialize and read the crontab
sleep 2

echo "Starting Flask app..."
# Start Flask app as the main process
# This will become PID 1, and signals will be properly forwarded
python app.py
