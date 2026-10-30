"""Leave Calendar settings. Edit the quotas to match your leave policy."""

# quota = days per calendar year, None means no limit
LEAVE_TYPES: dict[str, dict] = {
    "annual": {"label": "Annual leave", "quota": 18},
    "sick": {"label": "Sick leave", "quota": 8},
    "casual": {"label": "Casual leave", "quota": 6},
    "comp": {"label": "Comp off", "quota": None},
    "unpaid": {"label": "Unpaid leave", "quota": None},
}

MAX_IMPORT_ROWS = 1000
MAX_IMPORT_BYTES = 2 * 1024 * 1024
