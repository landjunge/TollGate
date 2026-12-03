"""Personal accounting (T03–T06, T08): accounts, usage, costs, budgets. Local file `User/accounting.db`, never synced.

Separate from the public tariff database on purpose: this holds *your* usage and credential *references* (never keys).
"""
from tollgate.accounting.db import connect, db_path  # noqa: F401
