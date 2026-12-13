"""Seed 2026 load-test employees, clients, sessions, invoices, and paystubs.

Usage:
    python scripts/seed_2026_load_test_data.py --allow-local-postgres

The script only adds records with identifiable test names/emails and is safe to
rerun. It does not remove or modify existing non-test employees or clients.
"""

import argparse
import calendar
import json
import random
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

from flask import current_app

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import inspect
from sqlalchemy.engine import make_url

from app import create_app, db
from app.models import (
    Activity,
    Client,
    Designation,
    Employee,
    Intervention,
    Invoice,
    PayRate,
    PayStub,
    PayStubItem,
)

SEED_TAG = "load-test-2026-v1"
YEAR = 2026
FIRST_MONTH = 1
LAST_MONTH = 11
EMPLOYEE_COUNT = 20
CLIENT_COUNT = 30
SESSIONS_PER_EMPLOYEE_PER_MONTH = 20
LOCATIONS = (
    ("Toronto", "ON"),
    ("Calgary", "AB"),
    ("Vancouver", "BC"),
    ("Ottawa", "ON"),
    ("Montreal", "QC"),
)
START_TIMES = (time(9), time(10, 30), time(13), time(14, 30))
REQUIRED_TABLES = (
    "activities",
    "clients",
    "designations",
    "employees",
    "interventions",
    "invoice_payments",
    "invoices",
    "payrates",
    "paystub_items",
    "paystubs",
)


def ensure_seed_database(app, allow_local_postgres):
    database_url = make_url(app.config.get("SQLALCHEMY_DATABASE_URI", ""))
    backend = database_url.get_backend_name()
    if backend == "sqlite":
        if not database_url.database or database_url.database == ":memory:":
            raise RuntimeError("The seeder requires a file-backed SQLite database.")
    elif backend == "postgresql":
        if database_url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise RuntimeError("Refusing to seed a non-local PostgreSQL database.")
        if not allow_local_postgres:
            raise RuntimeError(
                "The configured database is local PostgreSQL. Rerun with "
                "--allow-local-postgres to confirm this is a development database."
            )
    else:
        raise RuntimeError(f"Unsupported seed database backend: {backend}")

    missing_tables = [
        table for table in REQUIRED_TABLES if not inspect(db.engine).has_table(table)
    ]
    if missing_tables:
        raise RuntimeError(
            "Initialize or migrate the database before seeding. Missing tables: "
            + ", ".join(missing_tables)
        )


def employee_email(number):
    return f"loadtest-2026-employee-{number:02d}@example.invalid"


def ensure_test_employee_avatar(number):
    filename = f"loadtest-2026-employee-{number:02d}.svg"
    avatar_path = Path(current_app.config["PROFILE_PIC_FOLDER"]) / filename
    avatar_path.parent.mkdir(parents=True, exist_ok=True)
    if not avatar_path.exists():
        rng = random.Random(206000 + number)
        background = rng.choice(("#dbeafe", "#fce7f3", "#dcfce7", "#fef3c7", "#ede9fe"))
        skin = rng.choice(("#f2c6a0", "#d99b72", "#ac6a45", "#8d5524", "#f3d4b7", "#c68642"))
        hair = rng.choice(("#30241c", "#47322c", "#1f2937", "#704b37", "#242038"))
        shirt = rng.choice(("#2563eb", "#0f766e", "#7c3aed", "#be123c", "#c2410c"))
        face_width = rng.randint(16, 19)
        eye_y = rng.randint(40, 43)
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">
<rect width="96" height="96" rx="48" fill="{background}"/>
<path d="M12 96c2-20 15-31 36-31s34 11 36 31" fill="{shirt}"/>
<path d="M40 57h16v18H40z" fill="{skin}"/>
<ellipse cx="48" cy="42" rx="{face_width}" ry="23" fill="{skin}"/>
<path d="M29 39c0-17 8-27 19-27 13 0 20 10 20 25-6-4-10-9-12-15-6 8-15 12-27 13z" fill="{hair}"/>
<ellipse cx="41" cy="{eye_y}" rx="2" ry="2.5" fill="#263238"/>
<ellipse cx="55" cy="{eye_y}" rx="2" ry="2.5" fill="#263238"/>
<path d="M44 52c2 2 6 2 8 0" fill="none" stroke="#8a4b3b" stroke-width="2" stroke-linecap="round"/>
</svg>"""
        avatar_path.write_text(svg, encoding="utf-8")
    return (Path("data") / "profile_pic" / filename).as_posix()


def add_test_employee_avatars():
    updated = 0
    for number in range(1, EMPLOYEE_COUNT + 1):
        employee = Employee.query.filter_by(email=employee_email(number)).first()
        if not employee:
            continue
        filename = f"loadtest-2026-employee-{number:02d}.svg"
        avatar_path = (Path("data") / "profile_pic" / filename).as_posix()
        if not employee.profile_pic or employee.profile_pic == avatar_path:
            needs_update = not employee.profile_pic or not (
                Path(current_app.config["PROFILE_PIC_FOLDER"]) / filename
            ).exists()
            employee.profile_pic = ensure_test_employee_avatar(number)
            updated += int(needs_update)
    db.session.commit()
    return updated


def build_employees():
    created = []
    added = 0
    designations = {item.designation for item in Designation.query.all()}
    for position in ("Behaviour Analyst", "Therapist"):
        if position not in designations:
            db.session.add(Designation(designation=position))
    db.session.flush()

    for number in range(1, EMPLOYEE_COUNT + 1):
        position = "Behaviour Analyst" if number <= EMPLOYEE_COUNT // 2 else "Therapist"
        email = employee_email(number)
        employee = Employee.query.filter_by(email=email).first()
        if employee:
            if employee.position != position:
                raise RuntimeError(
                    f"Seed employee {email} exists with unexpected position "
                    f"{employee.position!r}."
                )
        else:
            employee = Employee(
                firstname=f"LoadTest {position.split()[0]} {number:02d}",
                lastname="2026",
                position=position,
                rba_number=f"LT26-BA-{number:03d}" if position == "Behaviour Analyst" else None,
                email=email,
                cell=f"416555{number:04d}",
                user_type="supervisor" if position == "Behaviour Analyst" else "therapist",
                is_active=True,
                login_enabled=False,
            )
            db.session.add(employee)
            added += 1
        avatar_path = (
            Path("data") / "profile_pic" / f"loadtest-2026-employee-{number:02d}.svg"
        ).as_posix()
        if not employee.profile_pic or employee.profile_pic == avatar_path:
            employee.profile_pic = ensure_test_employee_avatar(number)
        created.append(employee)

    db.session.flush()
    pay_rates = {}
    for number, employee in enumerate(created, start=1):
        pay_rate = PayRate.query.filter_by(employee_id=employee.id, client_id=None).first()
        if not pay_rate:
            rng = random.Random(202600 + number)
            rate = round(rng.uniform(32, 48) if employee.position == "Therapist"
                         else rng.uniform(42, 60), 2)
            pay_rate = PayRate(
                employee_id=employee.id,
                client_id=None,
                rate=rate,
                effective_date=date(YEAR, 1, 1),
            )
            db.session.add(pay_rate)
        pay_rates[employee.id] = pay_rate.rate

    return created, pay_rates, added


def build_clients(supervisors):
    created = []
    added = 0
    for number in range(1, CLIENT_COUNT + 1):
        email = f"loadtest-2026-parent-{number:02d}@example.invalid"
        client = Client.query.filter_by(parent_email=email).first()
        rng = random.Random(203000 + number)
        city, state = LOCATIONS[(number - 1) % len(LOCATIONS)]
        if client:
            if not client.firstname.startswith("LoadTest"):
                raise RuntimeError(f"Seed client email {email} is already in use.")
        else:
            client = Client(
                firstname=f"LoadTest Client {number:02d}",
                lastname="2026",
                dob=date(2009 + number % 12, (number - 1) % 12 + 1, 15),
                gender="Not specified",
                address1=f"{100 + number} Load Test Avenue",
                address2=None,
                city=city,
                state=state,
                zipcode=f"M{number % 10}A{number % 10}B{number % 10}",
                supervisor_id=supervisors[(number - 1) % len(supervisors)].id,
                parent_firstname=f"TestGuardian{number:02d}",
                parent_lastname="2026",
                parent_email=email,
                parent_cell=f"647555{number:04d}",
                cost_therapy=round(rng.uniform(110, 165), 2),
                cost_supervision=round(rng.uniform(135, 195), 2),
                is_active=True,
            )
            db.session.add(client)
            added += 1
        created.append(client)

    db.session.flush()
    return created, added


def build_month_sessions(month, employees, clients, activities):
    workdays = [
        date(YEAR, month, day)
        for day in range(1, calendar.monthrange(YEAR, month)[1] + 1)
        if date(YEAR, month, day).weekday() < 5
    ]
    if len(workdays) < SESSIONS_PER_EMPLOYEE_PER_MONTH:
        raise RuntimeError(f"Not enough weekdays in {YEAR}-{month:02d} to seed sessions.")

    start_date = date(YEAR, month, 1)
    end_date = date(YEAR, month, calendar.monthrange(YEAR, month)[1])
    employee_ids = [employee.id for employee in employees]
    client_ids = [client.id for client in clients]
    existing_sessions = Intervention.query.filter(
        Intervention.employee_id.in_(employee_ids),
        Intervention.client_id.in_(client_ids),
        Intervention.date.between(start_date, end_date),
    ).all()
    existing_keys = {
        (session.employee_id, session.date, session.start_time)
        for session in existing_sessions
    }

    added = 0
    for employee_number, employee in enumerate(employees, start=1):
        rng = random.Random(20261000 + month * 100 + employee_number)
        eligible_activities = (
            activities["Therapy"]
            if employee.position == "Therapist"
            else activities["Therapy"] + activities["Supervision"]
        )
        for session_date in sorted(rng.sample(workdays, SESSIONS_PER_EMPLOYEE_PER_MONTH)):
            start_time = rng.choice(START_TIMES)
            duration = rng.choice((1.0, 1.5, 2.0))
            client = rng.choice(clients)
            activity = rng.choice(eligible_activities)
            session_key = (employee.id, session_date, start_time)
            if session_key in existing_keys:
                continue
            end_time = (
                datetime.combine(session_date, start_time) + timedelta(hours=duration)
            ).time()
            db.session.add(
                Intervention(
                    client_id=client.id,
                    employee_id=employee.id,
                    intervention_type=activity,
                    date=session_date,
                    start_time=start_time,
                    end_time=end_time,
                    duration=duration,
                    file_names="[]",
                )
            )
            existing_keys.add(session_key)
            added += 1

    db.session.flush()
    month_sessions = Intervention.query.filter(
        Intervention.employee_id.in_(employee_ids),
        Intervention.client_id.in_(client_ids),
        Intervention.date.between(start_date, end_date),
    ).all()
    return month_sessions, added, start_date, end_date


def get_invoice_sequences():
    sequences = {}
    existing_numbers = db.session.query(Invoice.invoice_number).filter(
        Invoice.invoice_number.like(f"INV{YEAR}%")
    )
    for (invoice_number,) in existing_numbers:
        prefix = invoice_number[:9]
        suffix = invoice_number[9:]
        if len(prefix) == 9 and prefix[3:7] == str(YEAR) and suffix.isdigit():
            sequences[prefix] = max(sequences.get(prefix, 0), int(suffix))
    return sequences


def create_month_invoices(month, start_date, end_date, clients, sessions, sequences):
    clients_by_id = {client.id: client for client in clients}
    pending_by_client = {}
    for session in sessions:
        if not session.invoiced:
            pending_by_client.setdefault(session.client_id, []).append(session)

    added = 0
    invoice_date = date(YEAR, month, max(1, end_date.day - 6))
    for client_id, client_sessions in pending_by_client.items():
        client = clients_by_id[client_id]
        items = []
        for session in sorted(client_sessions, key=lambda row: (row.date, row.start_time)):
            category = session.activity.activity_category
            rate = client.cost_therapy if category == "Therapy" else client.cost_supervision
            cost = round(session.duration * rate, 2)
            items.append(
                {
                    "type": "intervention",
                    "intervention_id": session.id,
                    "date": session.date.isoformat(),
                    "activity": session.intervention_type,
                    "duration": float(session.duration),
                    "rate": float(rate),
                    "cost": float(cost),
                }
            )

        prefix = invoice_date.strftime("INV%Y%m")
        sequences[prefix] = sequences.get(prefix, 0) + 1
        invoice_number = f"{prefix}{sequences[prefix]:04d}"
        while Invoice.query.filter_by(invoice_number=invoice_number).first():
            sequences[prefix] += 1
            invoice_number = f"{prefix}{sequences[prefix]:04d}"

        invoice = Invoice(
            invoice_number=invoice_number,
            invoiced_date=invoice_date,
            payby_date=invoice_date + timedelta(days=14),
            client_id=client_id,
            date_from=start_date,
            date_to=end_date,
            total_cost=round(sum(item["cost"] for item in items), 2),
            status="Sent",
            paid_date=None,
            payment_comments=None,
            invoice_items=json.dumps(items),
        )
        db.session.add(invoice)
        db.session.flush()
        for session in client_sessions:
            session.invoiced = True
            session.invoice_number = invoice_number

        rng = random.Random(20262000 + month * 100 + client_id)
        payment_fraction = 1.0 if rng.random() < 0.25 else rng.uniform(0.65, 0.95)
        payment_amount = min(invoice.total_cost, round(invoice.total_cost * payment_fraction, 2))
        payment_day = rng.randint(invoice_date.day, end_date.day)
        invoice.add_payment(
            payment_amount,
            payment_date=date(YEAR, month, payment_day),
            transaction_number=f"{SEED_TAG}-{invoice_number}",
        )
        added += 1
    return added


def create_month_paystubs(month, end_date, employees, sessions, pay_rates):
    sessions_by_employee = {}
    for session in sessions:
        sessions_by_employee.setdefault(session.employee_id, []).append(session)

    added = 0
    period_start = date(YEAR, month, 1)
    for employee in employees:
        if PayStub.query.filter_by(
            employee_id=employee.id,
            period_start=period_start,
            period_end=end_date,
            notes=SEED_TAG,
        ).first():
            continue

        employee_sessions = sessions_by_employee.get(employee.id, [])
        if not employee_sessions:
            continue
        session_ids = [session.id for session in employee_sessions]
        already_paid = {
            session_id
            for (session_id,) in db.session.query(PayStubItem.intervention_id).filter(
                PayStubItem.intervention_id.in_(session_ids)
            )
        }
        unpaid_sessions = [
            session for session in employee_sessions if session.id not in already_paid
        ]
        if not unpaid_sessions:
            continue

        rate = pay_rates[employee.id]
        amounts = {
            session.id: round(session.duration * rate, 2)
            for session in unpaid_sessions
        }
        paystub = PayStub(
            employee_id=employee.id,
            period_start=period_start,
            period_end=end_date,
            generated_date=end_date,
            total_hours=round(sum(session.duration for session in unpaid_sessions), 2),
            total_amount=round(sum(amounts.values()), 2),
            notes=SEED_TAG,
            email_sent=False,
        )
        db.session.add(paystub)
        db.session.flush()
        for session in unpaid_sessions:
            db.session.add(
                PayStubItem(
                    paystub_id=paystub.id,
                    intervention_id=session.id,
                    client_id=session.client_id,
                    rate=rate,
                    hours=session.duration,
                    amount=amounts[session.id],
                )
            )
            session.is_paid = True
        added += 1
    return added


def seed_data():
    employees, pay_rates, employees_added = build_employees()
    supervisors = [employee for employee in employees if employee.position == "Behaviour Analyst"]
    clients, clients_added = build_clients(supervisors)
    db.session.commit()

    activities = {"Therapy": [], "Supervision": []}
    for activity_name, category in db.session.query(
        Activity.activity_name, Activity.activity_category
    ).all():
        if category in activities:
            activities[category].append(activity_name)
    if not activities["Therapy"] or not activities["Supervision"]:
        raise RuntimeError(
            "The database needs at least one Therapy and one Supervision activity."
        )
    activities = {category: sorted(names) for category, names in activities.items()}

    sequences = get_invoice_sequences()
    sessions_added = 0
    invoices_added = 0
    paystubs_added = 0
    for month in range(FIRST_MONTH, LAST_MONTH + 1):
        try:
            sessions, new_sessions, start_date, end_date = build_month_sessions(
                month, employees, clients, activities
            )
            sessions_added += new_sessions
            month_invoices = create_month_invoices(
                month, start_date, end_date, clients, sessions, sequences
            )
            month_paystubs = create_month_paystubs(
                month, end_date, employees, sessions, pay_rates
            )
            invoices_added += month_invoices
            paystubs_added += month_paystubs
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        print(
            f"{YEAR}-{month:02d}: added {new_sessions} sessions, "
            f"{month_invoices} invoices, {month_paystubs} paystubs."
        )

    print(
        f"Seed complete ({SEED_TAG}): added {employees_added} employees, "
        f"{clients_added} clients, {sessions_added} sessions, "
        f"{invoices_added} invoices, and {paystubs_added} paystubs."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-local-postgres",
        action="store_true",
        help="confirm that the configured localhost PostgreSQL database is for development",
    )
    parser.add_argument(
        "--avatars-only",
        action="store_true",
        help="add avatars to existing load-test employees without seeding other records",
    )
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        ensure_seed_database(app, args.allow_local_postgres)
        try:
            if args.avatars_only:
                updated = add_test_employee_avatars()
                print(f"Added avatars to {updated} existing load-test employees.")
                return
            seed_data()
        except Exception:
            db.session.rollback()
            raise


if __name__ == "__main__":
    main()
