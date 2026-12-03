"""Hausmeister: deterministic provider-data updater (A03). No resident AI agent; runs from a timer or manually."""
from tollgate.hausmeister.adapters import REGISTRY, SourceAdapter, openrouter_models, register  # noqa: F401
from tollgate.hausmeister.fetch import FetchError, fetch_raw  # noqa: F401
from tollgate.hausmeister.pipeline import run_due, run_source  # noqa: F401
