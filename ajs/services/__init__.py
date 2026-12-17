"""Services: the single write interface to the recruitment state.

The CLI, the REST API, the dashboard and the optional automation module all write
through these functions, so business rules (status history, deduplication, limits,
idempotency) live in one place. Services never commit unless stated; callers own
the transaction.
"""
