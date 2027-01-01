"""Domain errors. The API turns each into a response with a stable code that the
frontend and the tests can rely on."""

from __future__ import annotations


class DomainError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}


class NotAuthenticated(DomainError):
    status = 401
    code = "not_authenticated"


class Forbidden(DomainError):
    status = 403
    code = "forbidden"


class NotFound(DomainError):
    status = 404
    code = "not_found"


class Conflict(DomainError):
    status = 409
    code = "conflict"


class StaleVersion(Conflict):
    code = "stale_version"


class SegregationOfDuties(Conflict):
    code = "segregation_of_duties"


class Invalid(DomainError):
    status = 422
    code = "invalid"


class ReasonRequired(Invalid):
    code = "reason_required"


class SignatureFailed(DomainError):
    status = 401
    code = "signature_failed"


class TooManyRequests(DomainError):
    status = 429
    code = "too_many_requests"


class PrintFailed(DomainError):
    """A print that could not be made. Nothing is handed out, and the reader is told why."""
    status = 500
    code = "print_failed"
