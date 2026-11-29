from decimal import Decimal

LEAVE_POLICY = {
    "Vacation": {
        "initial_hours": Decimal("40.00"),
        "weekly_hours": Decimal("1.54"),
    },
    "Sick": {
        "initial_hours": Decimal("16.00"),
        "weekly_hours": Decimal("0.77"),
    },
    "Personal": {
        "initial_hours": Decimal("8.00"),
        "weekly_hours": Decimal("0.00"),
    },
}
