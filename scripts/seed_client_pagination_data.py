"""Seed 25 active demo clients for local client-card pagination testing.

Usage:
    python scripts/seed_client_pagination_data.py
    python scripts/seed_client_pagination_data.py --allow-non-sqlite
    python scripts/seed_client_pagination_data.py --remove
    python scripts/seed_client_pagination_data.py --remove --allow-non-sqlite
"""

import argparse
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import inspect
from sqlalchemy.engine import make_url

from app import create_app, db
from app.models import Client, Intervention, Invoice, Mileage, PayRate, PayStubItem

CLIENT_COUNT = 25
DEMO_EMAILS = [
    f"pagination-demo-parent-{number:02d}@example.invalid"
    for number in range(1, CLIENT_COUNT + 1)
]
CLIENT_REFERENCES = (Intervention, Invoice, Mileage, PayRate, PayStubItem)
LOCATIONS = (
    ("Toronto", "ON"),
    ("Calgary", "AB"),
    ("Vancouver", "BC"),
    ("Ottawa", "ON"),
    ("Montreal", "QC"),
)


def build_demo_client(number):
    city, state = LOCATIONS[(number - 1) % len(LOCATIONS)]
    has_secondary_parent = number % 2 == 0

    return Client(
        firstname=f"Pagination Demo {number:02d}",
        lastname="Client",
        dob=date(2012, (number - 1) % 12 + 1, 15),
        gender="Not specified",
        address1=f"{100 + number} Demo Street",
        address2=None,
        city=city,
        state=state,
        zipcode=f"T{number % 10}A{number % 10}B{number % 10}",
        supervisor_id=None,
        parent_firstname=f"Primary{number:02d}",
        parent_lastname="Guardian",
        parent_email=DEMO_EMAILS[number - 1],
        parent_cell=f"416555{number:04d}",
        parent2_firstname="Secondary" if has_secondary_parent else None,
        parent2_lastname=f"Guardian {number:02d}" if has_secondary_parent else None,
        parent2_email=(
            f"pagination-demo-secondary-{number:02d}@example.invalid"
            if has_secondary_parent
            else None
        ),
        parent2_cell=f"647555{number:04d}" if has_secondary_parent else None,
        is_active=True,
    )


def ensure_seed_database(app, allow_non_sqlite):
    database_url = make_url(app.config.get("SQLALCHEMY_DATABASE_URI", ""))
    if database_url.get_backend_name() == "sqlite":
        if not database_url.database or database_url.database == ":memory:":
            raise RuntimeError(
                "This seeder requires a file-backed database, not an in-memory SQLite database."
            )
    elif not allow_non_sqlite:
        raise RuntimeError(
            "The configured database is not SQLite. If this is your local development "
            "database, rerun with --allow-non-sqlite. Do not use this flag for production."
        )
    if not inspect(db.engine).has_table("clients"):
        raise RuntimeError(
            "The clients table does not exist. Initialize the local development database first."
        )


def seed_clients():
    existing_emails = {
        email
        for (email,) in db.session.query(Client.parent_email)
        .filter(Client.parent_email.in_(DEMO_EMAILS))
        .all()
    }

    added = 0
    for number, email in enumerate(DEMO_EMAILS, start=1):
        if email in existing_emails:
            continue
        db.session.add(build_demo_client(number))
        added += 1

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    print(f"Added {added} demo clients; {CLIENT_COUNT - added} already existed.")


def remove_clients():
    clients = Client.query.filter(Client.parent_email.in_(DEMO_EMAILS)).all()
    if not clients:
        print("No pagination demo clients found.")
        return

    client_ids = [client.id for client in clients]
    referenced_ids = set()
    for model in CLIENT_REFERENCES:
        referenced_ids.update(
            client_id
            for (client_id,) in db.session.query(model.client_id)
            .filter(model.client_id.in_(client_ids))
            .distinct()
            .all()
        )

    removable = [client for client in clients if client.id not in referenced_ids]
    protected = [client for client in clients if client.id in referenced_ids]

    for client in removable:
        db.session.delete(client)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    print(f"Removed {len(removable)} unreferenced demo clients.")
    if protected:
        print(
            f"Kept {len(protected)} demo clients that have interventions, invoices, "
            "mileage, pay rates, or pay-stub items."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--remove",
        action="store_true",
        help="remove unreferenced pagination demo clients",
    )
    parser.add_argument(
        "--allow-non-sqlite",
        action="store_true",
        help="allow the configured non-SQLite database (use only for local development)",
    )
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        ensure_seed_database(app, args.allow_non_sqlite)
        if args.remove:
            remove_clients()
        else:
            seed_clients()


if __name__ == "__main__":
    main()
