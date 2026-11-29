from datetime import datetime, timezone

from employee.models import LeaveBalance
from employee.leave_policy import LEAVE_POLICY


# This function initializes leave balances for a newly created employee.
# function logic:
#   determine the current calendar year
#   retrieve each leave type from the configured policy
#   create a yearly balance if it does not already exist
#   initialize used hours to zero
#   preserve existing balance records
def initialize_leave_balances(employee):
    current_year = datetime.now(timezone.utc).year
    balance_year = datetime(current_year, 1, 1, tzinfo=timezone.utc)

    for leave_type, policy in LEAVE_POLICY.items():
        LeaveBalance.objects.get_or_create(
            employee=employee,
            leave_type=leave_type,
            year=balance_year,
            defaults={
                "hour_balance": float(policy["initial_hours"]),
                "used_balance": 0.0,
            },
        )
