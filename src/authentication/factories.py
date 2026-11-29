"""Simple Factory, independent of Django ORM's authentication model."""
from dataclasses import dataclass

@dataclass(frozen=True)
class TAMSRole:
    user_id: int
    employee_id: int
    email: str
    role: str
    dashboard: str

class EmployeeRole(TAMSRole):
    pass

class ManagerRole(TAMSRole):
    pass

class AdministratorRole(TAMSRole):
    pass

class UserFactory:
    @staticmethod
    def create_user(user):
        mapping = {
            'employee': (EmployeeRole, 'employee:employee_dashboard'),
            'manager': (ManagerRole, 'manager:manager_dashboard'),
            'admin': (AdministratorRole, 'tams_admin:admin_dashboard'),
        }
        role = str(user.role).lower()
        if role not in mapping:
            raise ValueError('Unsupported TAMS role')
        cls, dashboard = mapping[role]
        return cls(user.pk, user.employee_id, user.email, role, dashboard)
