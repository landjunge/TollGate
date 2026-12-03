"""Provider tariff database (A01/S02): SQLite, versioned rows, append-only history.

Public data only: no keys, no tokens, no personal usage data (see docs/architecture/A05-security.md).
"""
from tollgate.providerdb.store import (  # noqa: F401
    SCHEMA_VERSION,
    ProviderDBError,
    SchemaTooNew,
    connect,
    current_rev,
    delta,
    init_schema,
    open_revision,
    price_as_of,
    schema_version,
    update_price,
)
