"""Exceptions raised by services; the CLI maps them to exit codes, the API to HTTP statuses."""

from __future__ import annotations


class ServiceError(Exception):
    """A user error (bad input, unknown id). CLI exit code 1."""

    exit_code = 1
    http_status = 422

    def __init__(self, message: str, *, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []


class NotFound(ServiceError):
    http_status = 404


class Conflict(ServiceError):
    http_status = 409


class PolicyBlocked(ServiceError):
    """Blocked by a policy from the profile (e.g. company limit). CLI exit code 2."""

    exit_code = 2
    http_status = 409
