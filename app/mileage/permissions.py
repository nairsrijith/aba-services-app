from sqlalchemy import or_

from app.models import Employee


MILEAGE_THERAPIST_POSITIONS = ('Therapist', 'Senior Therapist')
MILEAGE_EMPLOYEE_POSITIONS = (
    'Behaviour Analyst',
    *MILEAGE_THERAPIST_POSITIONS,
)


def mileage_employee_query(user):
    query = Employee.query.filter(Employee.is_active.is_(True))
    if user.user_type == 'supervisor':
        query = query.filter(or_(
            Employee.position.in_(MILEAGE_THERAPIST_POSITIONS),
            Employee.id == user.id,
        ))
    elif user.user_type not in ['admin', 'super']:
        query = query.filter(Employee.id == user.id)
    return query.filter(Employee.position.in_(MILEAGE_EMPLOYEE_POSITIONS))


def is_mileage_employee_eligible(employee):
    return employee.position in MILEAGE_EMPLOYEE_POSITIONS
