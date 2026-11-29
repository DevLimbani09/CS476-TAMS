from decimal import Decimal

# Example values — replace with the approved TAMS policy.
LEAVE_POLICY = {
    "vacation": {
        "initial_hours": Decimal("40.00"),
        "weekly_hours": Decimal("1.54"),
    },
    "sick": {
        "initial_hours": Decimal("16.00"),
        "weekly_hours": Decimal("0.77"),
    },
    "personal": {
        "initial_hours": Decimal("8.00"),
        "weekly_hours": Decimal("0.00"),
    },
}
