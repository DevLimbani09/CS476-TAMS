from employee.models import LeaveBalance
from employee.leave_policy import LEAVE_POLICY

# This function assigns initial leave balances when an employee is created.
# function logic:
#   loop through each leave type defined in the leave policy
#   check whether a balance already exists for the employee
#   create the balance if it does not exist
#   initialize used hours to zero
#   avoid resetting existing leave balances


def initialize_leave_balances(employee):

    for leave_type, policy in LEAVE_POLICY.items():

        LeaveBalance.objects.get_or_create(
            employee=employee,
            leave_type=leave_type,
            defaults={
                "hour_balance": float(policy["initial_hours"]),
                "used_balance": 0.0,
            },
        )
